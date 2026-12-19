import { fireEvent, render, screen } from "@testing-library/react";
import { mockFetch } from "../testing";
import { Account } from "./Account";

const me = { name: "Michael", email: "m@example.nl" };
const key = (id: string, label: string) => ({
  id,
  label,
  created_at: "2026-12-01T10:00:00Z",
  last_used_at: null,
});

test("removes a passkey after a second click and keeps the last one", async () => {
  const calls = mockFetch({
    "GET /api/auth/passkeys": [key("k1", "laptop"), key("k2", "old phone")],
    "DELETE /api/auth/passkeys/k2": [key("k1", "laptop")],
  });
  render(<Account me={me} onLoggedOut={() => {}} />);
  const removes = await screen.findAllByRole("button", { name: "Remove" });
  fireEvent.click(removes[1]);
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Remove for good" }));
  await screen.findAllByRole("button", { name: "Remove" });
  expect(calls.filter((c) => c.method === "DELETE").map((c) => c.path)).toEqual([
    "/api/auth/passkeys/k2",
  ]);
});

test("logs out everywhere", async () => {
  const calls = mockFetch({
    "GET /api/auth/passkeys": [key("k1", "laptop")],
    "POST /api/auth/logout-everywhere": undefined,
  });
  const out = vi.fn();
  render(<Account me={me} onLoggedOut={out} />);
  expect(
    ((await screen.findByRole("button", { name: "Remove" })) as HTMLButtonElement).disabled,
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Log out everywhere" }));
  await vi.waitFor(() => expect(out).toHaveBeenCalled());
  expect(calls.at(-1)?.path).toBe("/api/auth/logout-everywhere");
});
