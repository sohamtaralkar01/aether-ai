from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..agents.state import extract_json_object
from ..database import KnowledgeEntity, KnowledgeRelation
from .model_gateway import generate_with_metadata


async def extract_and_store_graph(
    session: AsyncSession,
    text: str,
    *,
    user_id: str = "local-dev-user",
    source_doc_id: str | None = None,
    model: str | None = None,
) -> tuple[int, int]:
    messages = [
        {
            "role": "system",
            "content": (
                "Extract key entities and relationships from the provided text as a lightweight knowledge graph. "
                "Include up to 10 entities and up to 10 relationships. Respond ONLY with valid JSON matching: "
                '{"entities": [{"name": "...", "type": "technology|concept|component|person|org"}], '
                '"relations": [{"source": "...", "target": "...", "relation": "uses|part_of|connects_to|supports", "evidence": "..."}]}'
            ),
        },
        {"role": "user", "content": text[:4000]},
    ]
    result = await generate_with_metadata(messages, model, temperature=0.1, max_tokens=700)
    parsed = extract_json_object(result.content) or {}

    raw_entities = parsed.get("entities") if isinstance(parsed.get("entities"), list) else []
    raw_relations = parsed.get("relations") if isinstance(parsed.get("relations"), list) else []

    entity_map: dict[str, KnowledgeEntity] = {}
    existing = await session.scalars(select(KnowledgeEntity).where(KnowledgeEntity.user_id == user_id))
    for item in existing:
        entity_map[item.normalized_name] = item

    new_entities = 0
    for item in raw_entities[:12]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()[:180]
        if not name:
            continue
        norm = name.lower()
        if norm in entity_map:
            continue
        entity = KnowledgeEntity(
            user_id=user_id,
            normalized_name=norm,
            name=name,
            entity_type=str(item.get("type", "concept")).strip()[:60] or "concept",
            source_doc_id=source_doc_id,
        )
        session.add(entity)
        await session.flush()
        entity_map[norm] = entity
        new_entities += 1

    new_relations = 0
    for item in raw_relations[:12]:
        if not isinstance(item, dict):
            continue
        src_name = str(item.get("source", "")).strip().lower()
        tgt_name = str(item.get("target", "")).strip().lower()
        rel_label = str(item.get("relation", "")).strip()[:100]
        if not src_name or not tgt_name or not rel_label or src_name == tgt_name:
            continue
        src_entity = entity_map.get(src_name)
        tgt_entity = entity_map.get(tgt_name)
        if not src_entity or not tgt_entity:
            continue
        exists = await session.scalar(
            select(KnowledgeRelation).where(
                KnowledgeRelation.source_entity_id == src_entity.id,
                KnowledgeRelation.target_entity_id == tgt_entity.id,
                KnowledgeRelation.relation == rel_label,
            )
        )
        if exists:
            continue
        session.add(
            KnowledgeRelation(
                source_entity_id=src_entity.id,
                target_entity_id=tgt_entity.id,
                relation=rel_label,
                evidence=str(item.get("evidence", "")).strip()[:300] or None,
            )
        )
        new_relations += 1

    await session.commit()
    return new_entities, new_relations
