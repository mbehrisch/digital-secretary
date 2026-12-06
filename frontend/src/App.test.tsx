import { render, screen } from "@testing-library/react";
import { App, SCREENS } from "./App";

const reply = (ok: boolean, body: unknown) => ({ ok, status: ok ? 200 : 401, json: async () => body });

test("shows the login when there is no session", async () => {
  globalThis.fetch = vi.fn().mockResolvedValue(reply(false, {})) as unknown as typeof fetch;
  render(<App />);
  expect(await screen.findByRole("button", { name: "Log in with passkey" })).toBeTruthy();
});

test("shows the five main screens once logged in", async () => {
  globalThis.fetch = vi.fn((url: string) =>
    Promise.resolve(
      url === "/api/auth/me"
        ? reply(true, { name: "Michael", email: "m@x.nl", role: "owner" })
        : reply(true, { status: "ok", version: "0.1.0", store: "memory" }),
    ),
  ) as unknown as typeof fetch;
  render(<App />);
  for (const s of SCREENS) expect(await screen.findByRole("button", { name: s })).toBeTruthy();
  expect(await screen.findByText("ok")).toBeTruthy();
  expect(screen.getByText("Michael")).toBeTruthy();
});
