"""Validated, logged, session-aware Sarvam calculator agent."""

import json
import logging
import math
import os
import threading
from time import perf_counter
from typing import Any, TypedDict

import httpx
from dotenv import load_dotenv
from langchain_core.tools import tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

load_dotenv()

logger = logging.getLogger(__name__)

_SUPPORTED_OPERATIONS = ("addition", "subtraction", "multiplication", "division")
_INVALID_OPERATION_MESSAGE = (
    "Choose addition, subtraction, multiplication, or division."
)
_CHAT_SYSTEM_PROMPT = """You are a friendly calculator assistant. Use the available
calculator tools for arithmetic requests and never calculate the result yourself.
If an operation or its numbers are unclear, ask a short follow-up question instead
of guessing. For unrelated questions, explain that you can help with addition,
subtraction, multiplication, and division."""


class CalculatorState(TypedDict, total=False):
    """Fields shared by the calculator's LangGraph nodes."""

    operation: str
    left: int | float
    right: int | float
    result: str
    error: str


class CalculatorAPIError(RuntimeError):
    """Raised when a Sarvam request fails due to an API or network error."""


class MalformedChatResponse(RuntimeError):
    """Raised when Sarvam returns a response that cannot be processed."""


def _validate_number(value: object, label: str) -> int | float:
    """Require a real, finite number; bool is deliberately not treated as one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number.")
    try:
        is_finite = math.isfinite(value)
    except OverflowError as error:
        raise ValueError(f"{label} must be a finite number.") from error
    if not is_finite:
        raise ValueError(f"{label} must be a finite number.")
    return value


@tool
def addition(left: float, right: float) -> float:
    """Add two finite numbers."""
    _validate_number(left, "left")
    _validate_number(right, "right")
    return left + right


@tool
def subtraction(left: float, right: float) -> float:
    """Subtract the right finite number from the left finite number."""
    _validate_number(left, "left")
    _validate_number(right, "right")
    return left - right


@tool
def multiplication(left: float, right: float) -> float:
    """Multiply two finite numbers."""
    _validate_number(left, "left")
    _validate_number(right, "right")
    return left * right


@tool
def division(left: float, right: float) -> float:
    """Divide the left finite number by the right finite number."""
    _validate_number(left, "left")
    _validate_number(right, "right")
    if right == 0:
        raise ValueError("Cannot divide by zero.")
    return left / right


_TOOLS = {
    "addition": addition,
    "subtraction": subtraction,
    "multiplication": multiplication,
    "division": division,
}
_CHAT_TOOLS = [
    convert_to_openai_tool(calculator_tool)
    for calculator_tool in _TOOLS.values()
]


def _route_operation(state: CalculatorState) -> str:
    """Route graph state to its selected calculator node."""
    operation = state.get("operation", "")
    return operation if operation in _TOOLS else "invalid"


def _run_tool(state: CalculatorState, operation: str) -> CalculatorState:
    """Execute one tool, recording the selection, duration, and any error."""
    started_at = perf_counter()
    logger.info("Calculator tool selected: %s", operation)
    try:
        left = _validate_number(state.get("left"), "left")
        right = _validate_number(state.get("right"), "right")
        result = _TOOLS[operation].invoke({"left": left, "right": right})
        result = _validate_number(result, "result")
        if isinstance(result, float) and result.is_integer():
            result = int(result)
    except (ArithmeticError, KeyError, TypeError, ValueError) as error:
        logger.warning(
            "Calculator tool failed: operation=%s duration_ms=%.2f error=%s",
            operation,
            (perf_counter() - started_at) * 1000,
            error,
        )
        return {"result": "", "error": str(error)}

    logger.info(
        "Calculator tool completed: operation=%s duration_ms=%.2f",
        operation,
        (perf_counter() - started_at) * 1000,
    )
    return {"result": str(result), "error": ""}


def _run_addition(state: CalculatorState) -> CalculatorState:
    return _run_tool(state, "addition")


def _run_subtraction(state: CalculatorState) -> CalculatorState:
    return _run_tool(state, "subtraction")


def _run_multiplication(state: CalculatorState) -> CalculatorState:
    return _run_tool(state, "multiplication")


def _run_division(state: CalculatorState) -> CalculatorState:
    return _run_tool(state, "division")


def _invalid_operation(state: CalculatorState) -> CalculatorState:
    """Return a consistent error state for unsupported operation names."""
    logger.warning("Unsupported calculator operation: %r", state.get("operation"))
    return {"result": "", "error": _INVALID_OPERATION_MESSAGE}


_builder = StateGraph(CalculatorState)
_builder.add_node("route", lambda state: state)
_builder.add_node("addition", _run_addition)
_builder.add_node("subtraction", _run_subtraction)
_builder.add_node("multiplication", _run_multiplication)
_builder.add_node("division", _run_division)
_builder.add_node("invalid", _invalid_operation)
_builder.add_edge(START, "route")
_builder.add_conditional_edges(
    "route",
    _route_operation,
    {**{operation: operation for operation in _TOOLS}, "invalid": "invalid"},
)
for _operation in (*_SUPPORTED_OPERATIONS, "invalid"):
    _builder.add_edge(_operation, END)
calculator_agent = _builder.compile()


def calculate(left: int | float, right: int | float, operation: str) -> str:
    """Validate inputs and run the selected arithmetic operation in LangGraph."""
    if operation not in _TOOLS:
        logger.warning("Unsupported calculator operation: %r", operation)
        return f"Error: {_INVALID_OPERATION_MESSAGE}"

    try:
        left = _validate_number(left, "left")
        right = _validate_number(right, "right")
    except ValueError as error:
        logger.warning("Invalid calculator input: %s", error)
        return f"Error: {error}"

    state = calculator_agent.invoke(
        {"left": left, "right": right, "operation": operation}
    )
    if state.get("error"):
        return f"Error: {state['error']}"
    return state["result"]


class CalculatorV2:
    """Calculator service with isolated in-memory chat history per conversation."""

    def __init__(self) -> None:
        self._conversations: dict[str, list[dict[str, str]]] = {}
        self._lock = threading.Lock()

    def clear_conversation(self, conversation_id: str) -> None:
        """Forget the chat history associated with one conversation ID."""
        with self._lock:
            self._conversations.pop(conversation_id, None)

    def _get_client(self, client: Any | None) -> Any:
        if client is not None:
            return client
        api_key = os.getenv("SARVAM_API_KEY")
        if not api_key:
            raise ValueError(
                "SARVAM_API_KEY is missing. Add it to your .env file or environment."
            )
        return SarvamAI(api_subscription_key=api_key)

    @staticmethod
    def _request_completion(client: Any, **kwargs: Any) -> Any:
        """Call Sarvam and translate transport/API failures into a safe error."""
        try:
            return client.chat.completions(**kwargs)
        except (ApiError, httpx.HTTPError) as error:
            logger.error("Sarvam API request failed: %s", type(error).__name__)
            raise CalculatorAPIError(
                "Sarvam could not complete the request. Check the API configuration "
                "or connection, then try again."
            ) from error

    @staticmethod
    def _extract_message(response: Any) -> Any:
        """Check the minimum response structure required by the chat flow."""
        try:
            choices = response.choices
            if not choices:
                logger.error("Sarvam returned no response choices")
                raise MalformedChatResponse("Sarvam returned no response choices.")
            message = choices[0].message
        except (AttributeError, IndexError, TypeError) as error:
            logger.error("Sarvam returned a malformed chat response")
            raise MalformedChatResponse(
                "Sarvam returned a malformed chat response."
            ) from error
        return message

    def respond(
        self,
        conversation_id: str,
        user_message: str,
        client: Any | None = None,
    ) -> str:
        """Answer a message while retaining prior turns for this conversation."""
        if not conversation_id.strip():
            raise ValueError("conversation_id must not be empty.")
        if not isinstance(user_message, str) or not user_message.strip():
            raise ValueError("user_message must not be empty.")

        with self._lock:
            history = list(self._conversations.get(conversation_id, []))

        sarvam_client = self._get_client(client)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _CHAT_SYSTEM_PROMPT},
            *history,
            {"role": "user", "content": user_message},
        ]
        model = os.getenv("SARVAM_MODEL", "sarvam-105b")
        response = self._request_completion(
            sarvam_client,
            model=model,
            messages=messages,
            tools=_CHAT_TOOLS,
            tool_choice="auto",
            temperature=0.1,
            max_tokens=300,
        )
        assistant_message = self._extract_message(response)
        tool_calls = getattr(assistant_message, "tool_calls", None) or []
        if not tool_calls:
            reply = getattr(assistant_message, "content", None)
            if not isinstance(reply, str) or not reply.strip():
                logger.error("Sarvam returned an empty assistant response")
                raise MalformedChatResponse("Sarvam returned an empty response.")
            self._save_turn(conversation_id, history, user_message, reply)
            return reply

        try:
            assistant_tool_message = assistant_message.model_dump(exclude_none=True)
            if not isinstance(assistant_tool_message, dict):
                raise TypeError("Assistant tool-call message must be an object.")
            messages.append(assistant_tool_message)
        except (AttributeError, TypeError, ValueError) as error:
            logger.exception("Malformed assistant tool-call message")
            raise MalformedChatResponse(
                "Sarvam returned a malformed calculator tool call."
            ) from error

        for tool_call in tool_calls:
            try:
                tool_id = tool_call.id
            except AttributeError as error:
                logger.warning("Rejected malformed calculator tool call: missing ID")
                raise MalformedChatResponse(
                    "Sarvam returned a calculator tool call without an ID."
                ) from error
            if not isinstance(tool_id, str) or not tool_id:
                logger.warning("Rejected malformed calculator tool call: invalid ID")
                raise MalformedChatResponse(
                    "Sarvam returned a calculator tool call with an invalid ID."
                )

            try:
                tool_name = tool_call.function.name
                raw_arguments = tool_call.function.arguments
                if tool_name not in _TOOLS:
                    raise ValueError(f"Unknown calculator tool: {tool_name}")
                arguments = json.loads(raw_arguments)
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be a JSON object.")
                if "left" not in arguments or "right" not in arguments:
                    raise ValueError("Tool arguments must include left and right.")
                left = _validate_number(arguments["left"], "left")
                right = _validate_number(arguments["right"], "right")
                logger.info("Sarvam selected calculator tool: %s", tool_name)
                result = calculate(left, right, tool_name)
            except (
                AttributeError,
                json.JSONDecodeError,
                KeyError,
                TypeError,
                ValueError,
            ) as error:
                logger.warning("Rejected malformed calculator tool call: %s", error)
                result = f"Error: {error}"

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_id,
                    "content": result,
                }
            )

        final_response = self._request_completion(
            sarvam_client,
            model=model,
            messages=messages,
            tools=_CHAT_TOOLS,
            tool_choice="none",
            temperature=0.1,
            max_tokens=300,
        )
        final_message = self._extract_message(final_response)
        reply = getattr(final_message, "content", None)
        if not isinstance(reply, str) or not reply.strip():
            logger.error("Sarvam returned an empty final response")
            raise MalformedChatResponse("Sarvam returned an empty final response.")

        self._save_turn(conversation_id, history, user_message, reply)
        return reply

    def _save_turn(
        self,
        conversation_id: str,
        prior_history: list[dict[str, str]],
        user_message: str,
        assistant_reply: str,
    ) -> None:
        with self._lock:
            self._conversations[conversation_id] = [
                *prior_history,
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": assistant_reply},
            ]


calculator_v2 = CalculatorV2()


def respond_to_chat(
    conversation_id: str,
    user_message: str,
    client: Any | None = None,
) -> str:
    """Convenience function using the module's default memory-enabled agent."""
    return calculator_v2.respond(conversation_id, user_message, client)


def clear_conversation(conversation_id: str) -> None:
    """Clear a conversation from the module's default agent memory."""
    calculator_v2.clear_conversation(conversation_id)
