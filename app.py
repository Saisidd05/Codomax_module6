"""Streamlit real-time AI chat UI for Nexa AI."""

from __future__ import annotations

import json
from pathlib import Path
import uuid
from typing import Any, Iterator

import streamlit as st

from rag.rag_service import RAGDocumentError, get_rag_service
from llm_service import (
    DEFAULT_BUDGET_USD,
    DEFAULT_MODEL,
    DEFAULT_SYSTEM_INSTRUCTION,
    ChatMessage,
    ChatRequest,
    LLMServiceError,
    get_available_models,
    is_api_configured,
    stream_chat_events,
)

st.set_page_config(
    page_title="Nexa AI — Real-time AI Chat Assistant",
    page_icon=":material/auto_awesome:",
    layout="wide",
)

SUGGESTIONS = {
    ":material/partly_cloudy_day: Live weather & time": "What is the weather and current local time right now?",
    ":material/newspaper: Latest live news": "What are the latest top news headlines in technology today?",
    ":material/currency_exchange: Live exchange rate": "Convert 100 USD to INR at today's live exchange rate and explain key factors.",
}

# Initialize session state in one place.
if "chats" not in st.session_state:
    initial_id = uuid.uuid4().hex
    st.session_state.chats = {initial_id: []}
    st.session_state.chat_id = initial_id
elif "chat_id" not in st.session_state:
    st.session_state.chat_id = next(iter(st.session_state.chats))

if "session_tokens" not in st.session_state:
    st.session_state.session_tokens = 0
if "session_cost_usd" not in st.session_state:
    st.session_state.session_cost_usd = 0.0

chats: dict[str, list[dict[str, Any]]] = st.session_state.chats
open_id: str = st.session_state.chat_id
messages = chats.setdefault(open_id, [])


def open_chat(chat_id: str) -> None:
    st.session_state.chat_id = chat_id


def new_chat() -> None:
    if chats[st.session_state.chat_id]:
        fresh_id = uuid.uuid4().hex
        chats[fresh_id] = []
        st.session_state.chat_id = fresh_id


def clear_current_chat() -> None:
    chats[st.session_state.chat_id] = []


def retry_last_prompt() -> None:
    st.session_state.retry_pending = True


def render_structured_response(structured: dict[str, Any], msg_id: str) -> None:
    confidence = str(structured.get("confidence", "high")).upper()
    st.caption(f"Structured output · Confidence: {confidence}")
    st.markdown(structured.get("summary", ""))

    if key_points := structured.get("key_points"):
        st.markdown("**Key points**")
        st.markdown("\n".join(f"- {item}" for item in key_points))

    if action_items := structured.get("action_items"):
        st.markdown("**Action items**")
        st.markdown("\n".join(f"- {item}" for item in action_items))

    with st.expander("View raw JSON", on_change="rerun", key=f"json_exp_{msg_id}"):
        st.json(structured)



def render_tool_logs(tool_logs: list[dict[str, Any]], msg_id: str) -> None:
    if not tool_logs:
        return
    with st.expander(f"Agent Tool Execution & RAG Context ({len(tool_logs)} call(s))", key=f"tools_exp_{msg_id}"):
        for log in tool_logs:
            st.markdown(f"**Step {log.get('step', 1)} · `{log.get('tool_name')}`** (`{log.get('status')}`)")
            c1, c2 = st.columns(2)
            with c1:
                st.caption("Arguments")
                st.code(json.dumps(log.get("args", {}), indent=2), language="json")
            with c2:
                st.caption("Output")
                st.code(json.dumps(log.get("result", {}), indent=2, default=str)[:1500], language="json")


# Sidebar controls
model_entries = get_available_models()
model_ids = [item["id"] for item in model_entries]
model_labels = {item["id"]: f"{item['label']} (${item['input_per_1m']}/${item['output_per_1m']}/1M)" for item in model_entries}

with st.sidebar:
    st.title("Nexa AI")
    st.caption("Real-time Gemini assistant")

    st.button(
        "New chat",
        icon=":material/edit_square:",
        width="stretch",
        on_click=new_chat,
        key="new_chat_btn",
    )

    non_empty_chats = [(cid, cmsgs) for cid, cmsgs in reversed(chats.items()) if cmsgs]
    if non_empty_chats:
        st.caption("Recent chats")
        with st.container(gap=None):
            for cid, cmsgs in non_empty_chats[:10]:
                first_text = cmsgs[0]["content"].replace("\n", " ")[:42]
                label = f"**{first_text}**" if cid == open_id else first_text
                st.button(
                    label,
                    type="tertiary",
                    wrap=False,
                    key=f"chat_{cid}",
                    on_click=open_chat,
                    args=(cid,),
                )

    st.divider()
    st.subheader("Model & parameters")

    default_index = model_ids.index(DEFAULT_MODEL) if DEFAULT_MODEL in model_ids else 0
    selected_model = st.selectbox(
        "Gemini model",
        options=model_ids,
        index=default_index,
        format_func=lambda mid: model_labels.get(mid, mid),
        key="model_select",
    )

    response_mode_label = st.segmented_control(
        "Response mode",
        options=["Live stream", "Structured JSON"],
        default="Live stream",
        key="response_mode_control",
    )
    response_mode = "structured" if response_mode_label == "Structured JSON" else "conversational"

    enable_live_tools = st.toggle(
        "Live data tools (weather, time, news, FX)",
        value=True,
        key="enable_live_tools_toggle",
    )

    system_instruction = st.text_area(
        "Custom instructions",
        value=DEFAULT_SYSTEM_INSTRUCTION,
        height=110,
        key="system_instruction_input",
    )

    temperature = st.slider(
        "Creativity (temperature)",
        min_value=0.0,
        max_value=1.0,
        value=0.7,
        step=0.1,
        key="temperature_slider",
    )

    top_p = st.slider(
        "Top-P",
        min_value=0.1,
        max_value=1.0,
        value=0.95,
        step=0.05,
        key="top_p_slider",
    )

    max_tokens = st.slider(
        "Maximum response tokens",
        min_value=128,
        max_value=32_768,
        value=8_192,
        step=512,
        key="max_tokens_slider",
    )

    history_window = st.slider(
        "Context window (messages)",
        min_value=2,
        max_value=40,
        value=20,
        step=2,
        key="history_window_slider",
    )

    st.divider()
    st.subheader("Document Knowledge Base (RAG)")
    rag_service = get_rag_service()
    uploaded_docs = st.file_uploader(
        "Upload PDF or TXT",
        type=["pdf", "txt"],
        accept_multiple_files=True,
        key="rag_uploader",
    )
    col_idx, col_samp = st.columns(2)
    with col_idx:
        if st.button("Index Files", use_container_width=True, disabled=not uploaded_docs, key="rag_index_btn"):
            for uf in uploaded_docs:
                try:
                    res = rag_service.index_document(uf.getvalue(), uf.name, replace_existing=True)
                    st.toast(f"Indexed {res['filename']} ({res.get('chunks_added', 0)} chunks)")
                except RAGDocumentError as exc:
                    st.error(str(exc))
    with col_samp:
        if st.button("Load Sample", use_container_width=True, key="rag_sample_btn"):
            sample_file = Path(__file__).resolve().parent / "data" / "nexa_overview.txt"
            if sample_file.exists():
                res = rag_service.index_document(sample_file.read_bytes(), sample_file.name, replace_existing=True)
                st.toast(f"Indexed {res['filename']} ({res.get('chunks_added', 0)} chunks)")

    indexed_list = rag_service.list_documents()
    if indexed_list:
        for doc in indexed_list:
            dc1, dc2 = st.columns([4, 1])
            with dc1:
                st.caption(f"📄 {doc['filename']} ({doc['chunk_count']} chunks)")
            with dc2:
                if st.button("🗑️", key=f"del_rag_{doc['filename']}", help=f"Delete {doc['filename']}"):
                    rag_service.delete_document(doc["filename"])
                    st.rerun()
    else:
        st.caption("No documents indexed yet.")

    st.divider()
    st.subheader("API cost & usage")

    budget_limit = st.slider(
        "Session budget cap ($ USD)",
        min_value=0.05,
        max_value=5.00,
        value=float(DEFAULT_BUDGET_USD),
        step=0.05,
        key="budget_limit_slider",
    )

    col_tok, col_cost = st.columns(2)
    with col_tok:
        st.metric("Session tokens", f"{st.session_state.session_tokens:,}")
    with col_cost:
        st.metric("Est. cost", f"${st.session_state.session_cost_usd:.4f}")

    budget_ratio = min(1.0, st.session_state.session_cost_usd / max(budget_limit, 0.01))
    st.progress(budget_ratio, text=f"{int(budget_ratio * 100)}% of ${budget_limit:.2f} budget used")

    col_clear, col_reset = st.columns(2)
    with col_clear:
        st.button("Clear chat", icon=":material/delete:", width="stretch", on_click=clear_current_chat, key="clear_chat_btn")
    with col_reset:
        if st.button("Reset usage", icon=":material/restart_alt:", width="stretch", key="reset_usage_btn"):
            st.session_state.session_tokens = 0
            st.session_state.session_cost_usd = 0.0
            st.rerun()

if not is_api_configured():
    st.error(
        "Set GEMINI_API_KEY in Nexa-AI/.env before sending prompts.",
        title="Gemini API key not configured",
    )

# Main header
st.header("Nexa AI")
st.caption(f"Model: {selected_model} · Mode: {response_mode_label or 'Live stream'} · Messages: {len(messages)}")

# Handle interrupted run retry or chat input
followup_slot = st.bottom.empty()
prompt = st.chat_input("Message Nexa AI...", submit_mode="stop")

stopped_interrupted = bool(messages) and messages[-1]["role"] == "user"
retrying = not prompt and stopped_interrupted and bool(st.session_state.pop("retry_pending", False))
if retrying:
    prompt = messages[-1]["content"]

if not messages and not prompt:
    st.subheader("How can I help today?")
    st.write("Stream real-time answers, generate structured JSON responses, and monitor token usage and API cost.")
    suggestions_slot = st.empty()
    picked = suggestions_slot.pills(
        "Starter prompts",
        list(SUGGESTIONS.keys()),
        label_visibility="collapsed",
        key=f"starter_{open_id}",
    )
    if picked:
        prompt = SUGGESTIONS[picked]
        suggestions_slot.empty()

# Follow-up suggestions from latest structured reply
if not prompt and messages and messages[-1].get("structured"):
    followups = messages[-1]["structured"].get("follow_ups") or []
    if followups:
        fkey = f"followup_{messages[-1]['id']}"
        if chosen := st.session_state.get(fkey):
            prompt = chosen
        else:
            with followup_slot.container():
                st.pills(
                    "Follow-up prompts",
                    followups,
                    label_visibility="collapsed",
                    wrap=False,
                    key=fkey,
                )

# Display existing conversation history
for msg in messages:
    with st.chat_message(msg["role"]):
        if msg["role"] == "assistant" and msg.get("structured"):
            render_structured_response(msg["structured"], msg["id"])
        else:
            st.markdown(msg["content"])
        if usage := msg.get("usage"):
            tools_label = ""
            if tools := usage.get("tools_used"):
                tools_label = f"Tools: {', '.join(dict.fromkeys(tools))} · "
            st.caption(
                f"{tools_label}{usage['prompt_tokens']} in / {usage['output_tokens']} out tokens · "
                f"${usage['estimated_cost_usd']:.6f}"
            )
            if tool_logs := usage.get("tool_logs"):
                render_tool_logs(tool_logs, msg["id"])

if not prompt and stopped_interrupted:
    with st.chat_message("assistant"):
        st.caption("This response was interrupted or failed.")
        st.button(
            "Try again",
            icon=":material/refresh:",
            type="tertiary",
            on_click=retry_last_prompt,
            key=f"retry_{open_id}_{len(messages)}",
        )

if prompt:
    if not retrying:
        user_msg = {"id": uuid.uuid4().hex, "role": "user", "content": prompt}
        messages.append(user_msg)
        with st.chat_message("user"):
            st.markdown(prompt)

    request_payload = ChatRequest(
        messages=[ChatMessage(role=m["role"], content=m["content"]) for m in messages],
        system_instruction=system_instruction,
        model=selected_model,
        temperature=temperature,
        top_p=top_p,
        max_tokens=max_tokens,
        history_window=history_window,
        response_mode=response_mode,
        enable_live_tools=enable_live_tools,
        session_spent_usd=st.session_state.session_cost_usd,
        budget_limit_usd=budget_limit,
    )

    with st.chat_message("assistant"):
        stream_state: dict[str, Any] = {"usage": None, "structured": None, "answer": ""}

        def token_generator() -> Iterator[str]:
            for event in stream_chat_events(request_payload):
                etype = event.get("event")
                if etype == "delta":
                    yield event.get("text", "")
                elif etype == "done":
                    stream_state["usage"] = event.get("usage")
                    stream_state["structured"] = event.get("structured")
                    stream_state["answer"] = event.get("answer", "")

        try:
            if response_mode == "structured":
                with st.spinner("Generating structured response..."):
                    for _ in token_generator():
                        pass
                reply_id = uuid.uuid4().hex
                if stream_state["structured"]:
                    render_structured_response(stream_state["structured"], reply_id)
                answer_text = stream_state["answer"]
            else:
                answer_text = st.write_stream(token_generator(), cursor=":primary[▍]")
                if not isinstance(answer_text, str):
                    answer_text = stream_state["answer"]
                reply_id = uuid.uuid4().hex

            usage = stream_state["usage"]
            if usage:
                st.session_state.session_tokens += int(usage.get("total_tokens", 0))
                st.session_state.session_cost_usd += float(usage.get("estimated_cost_usd", 0.0))
                tools_label = ""
                if tools := usage.get("tools_used"):
                    tools_label = f"Tools: {', '.join(dict.fromkeys(tools))} · "
                st.caption(
                    f"{tools_label}{usage['prompt_tokens']} in / {usage['output_tokens']} out tokens · "
                    f"${usage['estimated_cost_usd']:.6f}"
                )

            messages.append(
                {
                    "id": reply_id,
                    "role": "assistant",
                    "content": answer_text,
                    "structured": stream_state["structured"],
                    "usage": usage,
                }
            )
            chats[open_id] = chats.pop(open_id)
            st.rerun()

        except LLMServiceError as error:
            st.error(error.message, title=f"Error ({error.code})")
        except Exception as error:
            st.error(str(error), title="Unexpected error")
