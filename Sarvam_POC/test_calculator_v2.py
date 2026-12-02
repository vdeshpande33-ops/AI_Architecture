import unittest
from types import SimpleNamespace

import httpx

from calculator_v2 import (
    CalculatorAPIError,
    CalculatorV2,
    MalformedChatResponse,
    calculate,
)


class FakeMessage:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls

    def model_dump(self, exclude_none=True):
        message = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in self.tool_calls or []
            ],
        }
        if self.content is not None or not exclude_none:
            message["content"] = self.content
        return message


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=self.completions)
        self.responses = list(responses)
        self.requests = []

    def completions(self, **kwargs):
        self.requests.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _response(message):
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _tool_call(name, arguments, call_id="call-1"):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


class CalculatorV2Tests(unittest.TestCase):
    def test_all_four_operations(self):
        self.assertEqual(calculate(8, 2, "addition"), "10")
        self.assertEqual(calculate(8, 2, "subtraction"), "6")
        self.assertEqual(calculate(8, 2, "multiplication"), "16")
        self.assertEqual(calculate(8, 2, "division"), "4")

    def test_rejects_non_finite_and_non_numeric_inputs(self):
        for invalid in (float("nan"), float("inf"), float("-inf"), "3", True):
            with self.subTest(invalid=invalid):
                self.assertTrue(calculate(invalid, 2, "addition").startswith("Error:"))
        self.assertTrue(calculate(1e308, 1e308, "multiplication").startswith("Error:"))

    def test_division_by_zero_returns_error(self):
        self.assertEqual(
            calculate(8, 0, "division"),
            "Error: Cannot divide by zero.",
        )

    def test_invalid_operation_returns_error(self):
        self.assertIn("Choose addition", calculate(8, 2, "power"))

    def test_malformed_tool_arguments_are_returned_to_model(self):
        client = FakeClient(
            [
                _response(
                    FakeMessage(
                        tool_calls=[
                            _tool_call("addition", '{"left":', "malformed-1")
                        ]
                    )
                ),
                _response(FakeMessage(content="I couldn't parse that calculation.")),
            ]
        )
        agent = CalculatorV2()

        reply = agent.respond("malformed-test", "Add some numbers", client)

        self.assertEqual(reply, "I couldn't parse that calculation.")
        tool_result = client.requests[1]["messages"][-1]
        self.assertEqual(tool_result["role"], "tool")
        self.assertIn("Error:", tool_result["content"])

    def test_empty_model_response_is_reported_as_malformed(self):
        client = FakeClient([SimpleNamespace(choices=[])])

        with self.assertRaises(MalformedChatResponse):
            CalculatorV2().respond("empty-test", "Hello", client)

    def test_api_failure_is_translated_to_safe_error(self):
        client = FakeClient([httpx.ConnectError("private connection detail")])

        with self.assertRaisesRegex(CalculatorAPIError, "Check the API configuration"):
            CalculatorV2().respond("api-test", "Hello", client)

    def test_conversation_memory_is_isolated_and_can_be_cleared(self):
        client = FakeClient(
            [
                _response(FakeMessage(content="The sum is 5.")),
                _response(FakeMessage(content="The result is 6.")),
                _response(FakeMessage(content="Starting a new chat.")),
                _response(FakeMessage(content="Starting over.")),
            ]
        )
        agent = CalculatorV2()

        agent.respond("thread-1", "What is 2 + 3?", client)
        agent.respond("thread-1", "Now add 1", client)
        agent.respond("thread-2", "Hello", client)

        second_request_messages = client.requests[1]["messages"]
        self.assertEqual(
            [message["role"] for message in second_request_messages[-3:]],
            ["user", "assistant", "user"],
        )
        third_request_messages = client.requests[2]["messages"]
        self.assertEqual(
            [message["role"] for message in third_request_messages[-1:]],
            ["user"],
        )

        agent.clear_conversation("thread-1")
        agent.respond("thread-1", "Start over", client)
        self.assertEqual(
            [message["role"] for message in client.requests[3]["messages"][-1:]],
            ["user"],
        )


if __name__ == "__main__":
    unittest.main()
