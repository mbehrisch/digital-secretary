import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { mockFetch } from "../testing";
import { ChatPanel } from "./Chat";

test("asks a question and shows the conversation", async () => {
  const msgs = [
    {
      id: "m1",
      thread_id: "t1",
      role: "assistant",
      text: "Pay by 31 January 2027.",
      status: "done",
      model: "claude-opus-5-5",
      error: null,
      created_at: "2026-12-19T09:00:00Z",
    },
  ];
  const calls = mockFetch({
    "GET /api/threads/t1/chat": msgs,
    "POST /api/threads/t1/chat": { ...msgs[0], id: "m2", role: "user", status: "pending" },
  });
  render(<ChatPanel threadId="t1" />);
  expect(await screen.findByText("Pay by 31 January 2027.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Your question"), {
    target: { value: "Which reference?" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect(calls.find((c) => c.method === "POST")!.body).toEqual({ text: "Which reference?" });
});
