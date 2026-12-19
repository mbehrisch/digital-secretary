import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Draft } from "../api";
import { mockFetch } from "../testing";
import { DraftCard, DraftsPanel } from "./Drafts";

const base: Draft = {
  id: "dr1",
  thread_id: "t1",
  subject: "Bezwaar aanslag VPB 2025",
  body: "Geachte heer, mevrouw,",
  recipient: "Belastingdienst",
  instructions: "Object pro forma",
  status: "draft",
  model: "claude-opus-5-5",
  prompt_version: "draft.v1",
  approved_by: null,
  approved_at: null,
  notes: "- Fill in [datum]",
  error: null,
  created_at: "2026-12-19T08:00:00Z",
  updated_at: "2026-12-19T08:01:00Z",
};

test("asks Claude for a draft", async () => {
  const calls = mockFetch({ "POST /api/threads/t1/drafts": { ...base, status: "requested" } });
  const onChange = vi.fn();
  render(<DraftsPanel threadId="t1" drafts={[]} onChange={onChange} />);
  fireEvent.click(screen.getByRole("button", { name: "Ask Claude for a draft" }));
  fireEvent.change(screen.getByLabelText("What should it say?"), {
    target: { value: "Object pro forma" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Write draft" }));
  await waitFor(() => expect(onChange).toHaveBeenCalled());
  expect(calls[0].body).toEqual({ instructions: "Object pro forma", recipient: "" });
});

test("shows notes, saves edits before approving, and never offers to send", async () => {
  const calls = mockFetch({
    "PATCH /api/drafts/dr1": base,
    "POST /api/drafts/dr1/approve": { ...base, status: "approved" },
  });
  render(<DraftCard draft={base} onChange={() => {}} />);
  expect(screen.getByText("- Fill in [datum]")).toBeTruthy();
  const approve = screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement;
  expect(approve.disabled).toBe(false);

  fireEvent.change(screen.getByLabelText("Text"), { target: { value: "Geachte heer," } });
  expect(approve.disabled).toBe(true); // save first: what is approved is what is stored
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(calls[0].method).toBe("PATCH"));
  expect(calls[0].body).toMatchObject({ body: "Geachte heer," });
  expect(screen.queryByRole("button", { name: /send/i })).toBeNull();
});

test("an approved draft can be exported", () => {
  mockFetch({});
  render(<DraftCard draft={{ ...base, status: "approved", notes: "" }} onChange={() => {}} />);
  const link = screen.getByRole("link", { name: "Export for mail (.eml)" });
  expect(link.getAttribute("href")).toBe("/api/drafts/dr1/export?format=eml");
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});

test("asking for changes keeps unsaved edits", async () => {
  const calls = mockFetch({
    "PATCH /api/drafts/dr1": base,
    "POST /api/drafts/dr1/redraft": { ...base, status: "requested" },
  });
  render(<DraftCard draft={base} onChange={() => {}} />);
  fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "Bezwaar" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask for changes" }));
  fireEvent.change(screen.getByLabelText("What should change?"), {
    target: { value: "Shorter" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Rewrite" }));
  await waitFor(() => expect(calls.length).toBe(2));
  expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual([
    "PATCH /api/drafts/dr1",
    "POST /api/drafts/dr1/redraft",
  ]);
  expect(calls[1].body).toEqual({ instructions: "Shorter" });
});
