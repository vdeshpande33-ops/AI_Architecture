const message = process.argv.slice(2).join(" ").trim();

if (!message) {
  console.error('Usage: npm start -- "your message"');
  process.exitCode = 1;
} else {
  const apiUrl = process.env.AGENT_API_URL ?? "http://127.0.0.1:8000";

  try {
    const response = await fetch(`${apiUrl}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message })
    });

    if (!response.ok) {
      const details = await response.text();
      throw new Error(`Agent API returned ${response.status}: ${details}`);
    }

    const result: unknown = await response.json();
    if (
      typeof result !== "object" ||
      result === null ||
      !("reply" in result) ||
      typeof result.reply !== "string"
    ) {
      throw new Error("Agent API returned an invalid response.");
    }

    console.log(result.reply);
  } catch (error: unknown) {
    console.error(
      error instanceof Error ? error.message : "Could not reach the agent API."
    );
    process.exitCode = 1;
  }
}
