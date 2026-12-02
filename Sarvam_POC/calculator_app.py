import logging
import uuid

import streamlit as st

from calculator_v2 import (
    CalculatorAPIError,
    MalformedChatResponse,
    clear_conversation,
    respond_to_chat,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


st.set_page_config(page_title="Math Chat", page_icon="🧮", layout="centered")

st.markdown(
    """
    <style>
    .stApp {
        background: linear-gradient(145deg, #f3f7ff 0%, #edf3fa 100%);
    }
    .block-container {
        max-width: 760px;
        padding-top: 2rem;
    }
    [data-testid="stChatMessage"] {
        background: rgba(255, 255, 255, 0.8);
        border: 1px solid #dce5f1;
        border-radius: 16px;
        padding: 0.8rem 1rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🧮 Math Chat")
st.caption("Chat naturally. Sarvam AI routes arithmetic requests to calculator tools.")

if "calculator_conversation_id" not in st.session_state:
    st.session_state.calculator_conversation_id = str(uuid.uuid4())

if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = [
        {
            "role": "assistant",
            "content": "Hi! I can add, subtract, multiply, or divide. What would you like to calculate?",
        }
    ]

if st.button("Clear chat"):
    clear_conversation(st.session_state.calculator_conversation_id)
    st.session_state.chat_messages = []
    st.rerun()

for message in st.session_state.chat_messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

if prompt := st.chat_input("Ask me to calculate something..."):
    st.session_state.chat_messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                reply = respond_to_chat(
                    st.session_state.calculator_conversation_id,
                    prompt,
                )
            except (CalculatorAPIError, MalformedChatResponse, ValueError) as error:
                st.error(str(error))
            else:
                st.markdown(reply)
                st.session_state.chat_messages.append(
                    {"role": "assistant", "content": reply}
                )
