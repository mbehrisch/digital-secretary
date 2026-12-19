import { render, screen } from "@testing-library/react";
import { App, SCREENS } from "./App";
import { mockFetch } from "./testing";

const reply = (ok: boolean, body: unknown) => ({ ok, status: ok ? 200 : 401, json: async () => body });

test("shows the login when there is no session", async () => {
  globalThis.fetch = vi.fn().mockResolvedValue(reply(false, {})) as unknown as typeof fetch;
  render(<App />);
  expect(await screen.findByRole("button", { name: "Log in with passkey" })).toBeTruthy();
});

test("shows the five main screens once logged in", async () => {
  window.location.hash = "";
  mockFetch({ "GET /api/auth/me": { name: "Michael", email: "m@x.nl", role: "owner" } });
  render(<App />);
  for (const s of SCREENS) expect(await screen.findByRole("button", { name: s })).toBeTruthy();
  expect(screen.getByText("Michael")).toBeTruthy();
});
