# Implement a calculator agent that uses LangGraph to route arithmetic operations
# Import required modules
import json
import os
import sys
from typing import Any, TypedDict

from dotenv import load_dotenv
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from sarvamai import SarvamAI

load_dotenv()

# LangGraph shares this state between its router and operation nodes. The chat
# model never calculates results itself; the selected graph node does.


class CalculatorState(TypedDict, total=False):
    operation: str
    left: int | float
    right: int | float
    result: str
    error: str


@tool
def addition(left: float, right: float) -> float:
    """Add two numbers."""
    return left + right


@tool
def subtraction(left: float, right: float) -> float:
    """Subtract the right number from the left number."""
    return left - right


@tool
def multiplication(left: float, right: float) -> float:
    """Multiply two numbers."""
    return left * right


@tool
def division(left: float, right: float) -> float:
    """Divide the left number by the right number."""
    if right == 0:
        raise ValueError("Cannot divide by zero.")
    return left / right


_TOOLS = {
    "addition": addition,
    "subtraction": subtraction,
    "multiplication": multiplication,
    "division": division,
}


# Convert the calculator tools to the schema accepted by Sarvam chat completions.
_CHAT_TOOLS = [
    convert_to_openai_tool(calculator_tool)
    for calculator_tool in _TOOLS.values()
]
_CHAT_SYSTEM_PROMPT = """You are a friendly calculator assistant. Use the available
calculator tools for arithmetic requests and never calculate the result yourself.
If an operation or its numbers are unclear, ask a short follow-up question instead
of guessing. For unrelated questions, explain that you can help with addition,
subtraction, multiplication, and division."""


def _route_operation(state: CalculatorState) -> str:
    """Choose a supported tool branch, or route to the invalid-operation node."""
    operation = state.get("operation", "")
    return operation if operation in _TOOLS else "invalid"


def _run_tool(state: CalculatorState, operation: str) -> CalculatorState:
    """Run a registered calculator tool and return its result in graph state."""
    try:
        result = _TOOLS[operation].invoke(
            {"left": state["left"], "right": state["right"]}
        )
    except (ArithmeticError, KeyError, TypeError, ValueError) as error:
        return {"result": "", "error": str(error)}
    # Keep whole-number results readable, e.g. "6" instead of "6.0".
    if isinstance(result, float) and result.is_integer():
        result = int(result)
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
    """Return a clear error if the requested operation has no graph branch."""
    return {
        "result": "",
        "error": "Choose addition, subtraction, multiplication, or division.",
    }


# Keep the router and each arithmetic operation as separate graph nodes so the
# chosen path is explicit and future operations can be added independently.
_builder = StateGraph(CalculatorState)
_builder.add_node("addition", _run_addition)
_builder.add_node("subtraction", _run_subtraction)
_builder.add_node("multiplication", _run_multiplication)
_builder.add_node("division", _run_division)
_builder.add_node("invalid", _invalid_operation)
_builder.add_edge(START, "route")
_builder.add_node("route", lambda state: state)
_builder.add_conditional_edges(
    "route",
    _route_operation,
    {
        "addition": "addition",
        "subtraction": "subtraction",
        "multiplication": "multiplication",
        "division": "division",
        "invalid": "invalid",
    },
)
for operation in (*_TOOLS, "invalid"):
    _builder.add_edge(operation, END)
calculator_agent = _builder.compile()

def calculate(left: int | float, right: int | float, operation: str) -> str:
    """Validate an operation and run it through the LangGraph workflow."""
    if operation not in _TOOLS:
        return "Error: Choose addition, subtraction, multiplication, or division."

    state = calculator_agent.invoke(
        {"left": left, "right": right, "operation": operation}
    )
    if state.get("error"):
        return f"Error: {state['error']}"
    return state["result"]


def respond_to_chat(
    conversation: list[dict[str, str]],
    client: Any | None = None,
) -> str:
    """Reply to chat and route requested calculations through LangGraph.

    The optional client supports offline tests; normal app calls create a client
    using the API key from the environment.
    """
    api_key = os.getenv("SARVAM_API_KEY")
    if client is None:
        if not api_key:
            raise ValueError(
                "SARVAM_API_KEY is missing. Add it to your .env file or environment."
            )
        client = SarvamAI(api_subscription_key=api_key)

    # Give Sarvam the chat history and tool definitions to identify calculation
    # intent and decide whether a calculator operation is needed.
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _CHAT_SYSTEM_PROMPT},
        *conversation,
    ]
    response = client.chat.completions(
        model=os.getenv("SARVAM_MODEL", "sarvam-105b"),
        messages=messages,
        tools=_CHAT_TOOLS,
        tool_choice="auto",
        temperature=0.1,
        max_tokens=300,
    )
    assistant_message = response.choices[0].message
    tool_calls = assistant_message.tool_calls or []
    if not tool_calls:
        return assistant_message.content or "I couldn't come up with a response. Please try again."

    # Keep Sarvam's tool-call message before adding results for its calls.
    messages.append(assistant_message.model_dump(exclude_none=True))
    for tool_call in tool_calls:
        tool_name = tool_call.function.name
        try:
            arguments = json.loads(tool_call.function.arguments)

            # Treat model arguments as untrusted: execute only registered tools
            # and require both operands to be numeric.
            if tool_name not in _TOOLS:
                raise ValueError(f"Unknown calculator tool: {tool_name}")
            if not isinstance(arguments, dict):
                raise ValueError("Calculator tool arguments must be an object.")
            left = arguments["left"]
            right = arguments["right"]
            if (
                isinstance(left, bool)
                or not isinstance(left, (int, float))
                or isinstance(right, bool)
                or not isinstance(right, (int, float))
            ):
                raise ValueError("Calculator tool operands must be numbers.")
            result = calculate(left, right, tool_name)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            result = f"Error: {error}"

        # The call ID links this result to the corresponding assistant request.
        messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": result,
            }
        )

    # Include the schemas alongside tool-call history. Disable more tool calls
    # here because this request is only for Sarvam's final chat response.
    final_response = client.chat.completions(
        model=os.getenv("SARVAM_MODEL", "sarvam-105b"),
        messages=messages,
        tools=_CHAT_TOOLS,
        tool_choice="none",
        temperature=0.1,
        max_tokens=300,
    )
    final_message = final_response.choices[0].message
    if final_message.content:
        return final_message.content
    return "\n".join(message["content"] for message in messages if message["role"] == "tool")


if __name__ == "__main__":
    # Accept either operation and operands as CLI arguments or prompt for them.
    if len(sys.argv) == 4:
        selected_operation, left_arg, right_arg = sys.argv[1:]
        try:
            print(calculate(float(left_arg), float(right_arg), selected_operation))
        except ValueError as error:
            raise SystemExit(f"Both operands must be numbers: {error}") from error
    else:
        selected_operation = input(
            "Operation (addition, subtraction, multiplication, division): "
        ).strip().lower()
        try:
            left_value = float(input("Left number: "))
            right_value = float(input("Right number: "))
        except ValueError as error:
            raise SystemExit(f"Both operands must be numbers: {error}") from error
        print(calculate(left_value, right_value, selected_operation))
