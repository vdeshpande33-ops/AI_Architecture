type ChatRole = "user" | "assistant";
type ChatTurn = { role: ChatRole; content: string };
type BookingStep = "city" | "movie" | "date" | "tickets";
type BookingDetails = {
  city?: string;
  movie?: string;
  date?: string;
  tickets?: number;
  showtime?: MockShowtime;
};
type MockShowtime = {
  showtime_id: string;
  city: string;
  movie: string;
  date: string;
  cinema: string;
  time: string;
  price_per_ticket: number;
  seats_remaining: number;
};
type MockBookingReceipt = {
  booking_id: string;
  cinema: string;
  movie: string;
  date: string;
  time: string;
  ticket_count: number;
  total_price: number;
  demo: boolean;
  notice: string;
};

function getElement<T extends HTMLElement>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) {
    throw new Error(`Chat UI is missing required element: ${selector}`);
  }
  return element;
}

const messages = getElement<HTMLElement>("#messages");
const form = getElement<HTMLFormElement>("#chat-form");
const input = getElement<HTMLInputElement>("#message-input");
const sendButton = getElement<HTMLButtonElement>("#send-button");
const bookingButton = getElement<HTMLButtonElement>("#book-movie");
const newChatButton = getElement<HTMLButtonElement>("#new-chat");

const history: ChatTurn[] = [];
let bookingStep: BookingStep | null = null;
let booking: BookingDetails = {};
let confirmationButton: HTMLButtonElement | null = null;

function appendMessage(role: ChatRole, content: string): HTMLElement {
  const message = document.createElement("div");
  message.className = `message ${role}`;
  message.textContent = content;
  messages.append(message);
  messages.scrollTop = messages.scrollHeight;
  return message;
}

function localDateString(date: Date): string {
  const localDate = new Date(date);
  localDate.setMinutes(localDate.getMinutes() - localDate.getTimezoneOffset());
  return localDate.toISOString().slice(0, 10);
}

function startBooking(): void {
  confirmationButton?.remove();
  confirmationButton = null;
  booking = {};
  bookingStep = "city";
  input.type = "text";
  input.removeAttribute("min");
  input.removeAttribute("max");
  appendMessage("assistant", "Let's plan your movie outing. Which city should I use?");
  input.placeholder = "Enter your city";
  input.focus();
}

function addBookingDetail(value: string): void {
  if (bookingStep === "city") {
    booking.city = value;
    bookingStep = "movie";
    appendMessage("assistant", "What movie would you like to watch?");
    input.placeholder = "Enter the movie title";
    return;
  }

  if (bookingStep === "movie") {
    booking.movie = value;
    bookingStep = "date";
    appendMessage("assistant", "What date would you prefer? Use YYYY-MM-DD.");
    input.type = "date";
    input.min = localDateString(new Date());
    input.placeholder = "Choose a date";
    return;
  }

  if (bookingStep === "date") {
    const date = new Date(`${value}T00:00:00Z`);
    if (
      !/^\d{4}-\d{2}-\d{2}$/.test(value) ||
      Number.isNaN(date.getTime()) ||
      date.toISOString().slice(0, 10) !== value ||
      value < localDateString(new Date())
    ) {
      appendMessage("assistant", "Please choose a valid date today or later.");
      return;
    }

    booking.date = value;
    bookingStep = "tickets";
    input.type = "number";
    input.min = "1";
    input.max = "10";
    input.placeholder = "Number of tickets (1-10)";
    appendMessage("assistant", "How many tickets do you need? (1-10)");
    return;
  }

  const ticketCount = Number(value);
  if (!Number.isInteger(ticketCount) || ticketCount < 1 || ticketCount > 10) {
    appendMessage("assistant", "Please enter a whole number from 1 to 10.");
    return;
  }

  booking.tickets = ticketCount;
  bookingStep = null;
  input.type = "text";
  input.removeAttribute("min");
  input.removeAttribute("max");
  input.placeholder = "Ask a question or enter a booking detail";

  appendMessage(
    "assistant",
    "Searching the fictional demo catalog. These are not live listings."
  );
  void searchDemoShowtimes();
}

function isMockShowtime(value: unknown): value is MockShowtime {
  if (typeof value !== "object" || value === null) return false;
  return (
    "showtime_id" in value &&
    typeof value.showtime_id === "string" &&
    "city" in value &&
    typeof value.city === "string" &&
    "cinema" in value &&
    typeof value.cinema === "string" &&
    "movie" in value &&
    typeof value.movie === "string" &&
    "date" in value &&
    typeof value.date === "string" &&
    "time" in value &&
    typeof value.time === "string" &&
    "price_per_ticket" in value &&
    typeof value.price_per_ticket === "number" &&
    "seats_remaining" in value &&
    typeof value.seats_remaining === "number"
  );
}

function isMockBookingReceipt(value: unknown): value is MockBookingReceipt {
  if (typeof value !== "object" || value === null) return false;
  return (
    "booking_id" in value &&
    typeof value.booking_id === "string" &&
    "cinema" in value &&
    typeof value.cinema === "string" &&
    "movie" in value &&
    typeof value.movie === "string" &&
    "date" in value &&
    typeof value.date === "string" &&
    "time" in value &&
    typeof value.time === "string" &&
    "ticket_count" in value &&
    typeof value.ticket_count === "number" &&
    "total_price" in value &&
    typeof value.total_price === "number" &&
    "demo" in value &&
    value.demo === true &&
    "notice" in value &&
    typeof value.notice === "string"
  );
}

async function searchDemoShowtimes(): Promise<void> {
  try {
    const response = await fetch("/demo/showtimes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        city: booking.city,
        movie: booking.movie,
        date: booking.date
      })
    });

    if (!response.ok) {
      throw new Error(`Demo search failed: ${await response.text()}`);
    }

    const result: unknown = await response.json();
    if (!Array.isArray(result) || !result.every(isMockShowtime)) {
      throw new Error("Demo provider returned invalid showtime data.");
    }

    for (const showtime of result) {
      const card = document.createElement("article");
      card.className = "showtime-card";
      const details = document.createElement("p");
      details.textContent =
        `${showtime.cinema} · ${showtime.time} · ` +
        `₹${showtime.price_per_ticket} per ticket · ` +
        `${showtime.seats_remaining} demo seats`;
      const selectButton = document.createElement("button");
      selectButton.type = "button";
      selectButton.className = "secondary";
      selectButton.textContent = "Select demo showtime";
      selectButton.addEventListener("click", () => selectDemoShowtime(showtime));
      card.append(details, selectButton);
      messages.append(card);
    }
    messages.scrollTop = messages.scrollHeight;
  } catch (error: unknown) {
    appendMessage(
      "assistant",
      error instanceof Error ? error.message : "Could not search demo showtimes."
    );
  }
}

function selectDemoShowtime(showtime: MockShowtime): void {
  if (!booking.tickets) {
    appendMessage("assistant", "Start a new demo booking and choose the ticket count first.");
    return;
  }

  confirmationButton?.remove();
  booking.showtime = showtime;
  const prompt = appendMessage(
    "assistant",
    `Selected ${showtime.movie} at ${showtime.cinema}, ${showtime.time}. ` +
      `Demo total: ₹${showtime.price_per_ticket * booking.tickets}. ` +
      "Confirm to create a simulated reservation; no real tickets or payment."
  );
  const button = document.createElement("button");
  button.type = "button";
  button.className = "primary";
  button.textContent = "Confirm demo reservation";
  button.addEventListener("click", () => {
    void confirmDemoBooking(showtime, booking.tickets ?? 0, button);
  });
  prompt.append(document.createElement("br"), button);
  confirmationButton = button;
}

async function confirmDemoBooking(
  showtime: MockShowtime,
  ticketCount: number,
  button: HTMLButtonElement
): Promise<void> {
  button.disabled = true;
  try {
    const response = await fetch("/demo/book", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        showtime_id: showtime.showtime_id,
        ticket_count: ticketCount
      })
    });
    if (!response.ok) {
      throw new Error(`Demo reservation failed: ${await response.text()}`);
    }

    const result: unknown = await response.json();
    if (!isMockBookingReceipt(result)) {
      throw new Error("Demo provider returned an invalid reservation.");
    }

    appendMessage(
      "assistant",
      `Demo reservation ${result.booking_id} created for ${result.ticket_count} ` +
        `ticket(s). ${result.notice}`
    );
  } catch (error: unknown) {
    appendMessage(
      "assistant",
      error instanceof Error ? error.message : "Could not create demo reservation."
    );
    button.disabled = false;
  }
}

async function askAgent(message: string): Promise<void> {
  sendButton.disabled = true;
  input.disabled = true;
  try {
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, history: history.slice(-12) })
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

    const reply = result.reply;
    history.push({ role: "user", content: message }, { role: "assistant", content: reply });
    appendMessage("assistant", reply);
  } catch (error: unknown) {
    appendMessage(
      "assistant",
      error instanceof Error ? error.message : "Could not reach the agent API."
    );
  } finally {
    sendButton.disabled = false;
    input.disabled = false;
    input.focus();
  }
}

appendMessage(
  "assistant",
  "Hi! I can search fictional demo showtimes and create a simulated reservation. " +
    "Nothing here is a real cinema listing or ticket."
);

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message) return;

  appendMessage("user", message);
  input.value = "";

  if (bookingStep) {
    addBookingDetail(message);
  } else {
    void askAgent(message);
  }
});

bookingButton.addEventListener("click", startBooking);

newChatButton.addEventListener("click", () => {
  messages.replaceChildren();
  history.length = 0;
  confirmationButton?.remove();
  confirmationButton = null;
  bookingStep = null;
  booking = {};
  input.type = "text";
  input.removeAttribute("min");
  input.removeAttribute("max");
  input.placeholder = "Ask a question or enter a booking detail";
  appendMessage("assistant", "New chat started. What movie outing can I help you plan?");
});
