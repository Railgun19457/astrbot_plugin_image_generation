"""Bind task access to origin, sender and (for agents) conversation."""


def owns_task(record, event, *, check_conversation=True):
    if (
        not record.sender_id
        or record.sender_id != str(event.get_sender_id())
        or record.unified_msg_origin != event.unified_msg_origin
    ):
        return False
    if not check_conversation or not record.conversation_id:
        return True
    req = event.get_extra("provider_request")
    cid = getattr(getattr(event, "agent_session", None), "session_id", None) or getattr(
        getattr(req, "conversation", None), "cid", ""
    )
    return record.conversation_id == str(cid)
