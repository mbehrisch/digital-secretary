import { render, screen } from "@testing-library/react";
import { App, SCREENS } from "./App";

test("shows the five main screens in the navigation", async () => {
  globalThis.fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ status: "ok", version: "0.1.0", store: "memory" }),
  }) as unknown as typeof fetch;
  render(<App />);
  for (const s of SCREENS) expect(screen.getByRole("button", { name: s })).toBeTruthy();
  expect(await screen.findByText("ok")).toBeTruthy();
});
