from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..database import Conversation, Message, get_session
from ..schemas import ChatRequest, ChatResponse, ConversationOut, FreeTrialStatusOut, MessageOut
from ..services.auth import AuthUser
from ..services.free_trial import FreeTrialExceeded, get_free_trial_status
from ..services.model_gateway import ModelUnavailable, generate_with_metadata
from ..services.rate_limit import limit_llm_requests, limit_read_requests

router = APIRouter(prefix="/api/v1", tags=["chat"])


@router.post("/conversations", response_model=ConversationOut)
async def create_conversation(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    conversation = Conversation(user_id=user.id)
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    result = await session.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.created_at.desc())
        .limit(50)
    )
    return list(result)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def get_messages(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    conversation = await session.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    result = await session.scalars(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)
    )
    return list(result)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    conversation = await session.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await session.delete(conversation)
    await session.commit()
    return {"deleted": True, "id": conversation_id}


@router.get("/chat/trial-status", response_model=FreeTrialStatusOut)
async def chat_trial_status(user: AuthUser = Depends(limit_read_requests)):
    return await get_free_trial_status(user.id)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_llm_requests),
):
    if payload.conversation_id:
        conversation = await session.get(Conversation, payload.conversation_id)
        if not conversation or conversation.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        title = " ".join(payload.message.split())[:60] or "New conversation"
        conversation = Conversation(user_id=user.id, title=title)
        session.add(conversation)
        await session.flush()

    history_result = await session.scalars(
        select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at.desc()).limit(12)
    )
    history = list(reversed(list(history_result)))
    user_message = Message(conversation_id=conversation.id, role="user", content=payload.message)
    session.add(user_message)
    await session.flush()

    model_messages = [
        {
            "role": "system",
            "content": (
                "You are AETHER, a helpful general-purpose AI assistant. Be accurate, clear, and honest. "
                "If you are uncertain, say so. Do not claim to have used tools or searched the web unless you did."
            ),
        }
    ]
    model_messages.extend({"role": item.role, "content": item.content} for item in history)
    model_messages.append({"role": "user", "content": payload.message})

    try:
        result = await generate_with_metadata(
            model_messages,
            payload.model,
            user_id=user.id,
            feature="chat",
            db_session=session,
        )
    except FreeTrialExceeded as exc:
        await session.rollback()
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ModelUnavailable as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    assistant_message = Message(conversation_id=conversation.id, role="assistant", content=result.content)
    session.add(assistant_message)
    await session.commit()
    await session.refresh(assistant_message)
    return ChatResponse(
        conversation_id=conversation.id,
        message=assistant_message,
        model=result.model,
        trial_remaining=result.trial_remaining,
    )
