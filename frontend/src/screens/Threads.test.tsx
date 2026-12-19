import { fireEvent, render, screen } from "@testing-library/react";
import { mockFetch } from "../testing";
import { ThreadView } from "./Threads";

const thread = {
  id: "t1",
  title: "Triplex VPB 2025",
  module: "taxes",
  entity_id: null,
  status: "open",
  template: null,
  checklist: [],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

test("lists the thread's references with a copy button", async () => {
  mockFetch({
    "GET /api/threads/t1": {
      thread,
      items: [],
      documents: [],
      deadlines: [],
      drafts: [],
      facts: [],
      contacts: [],
      references: [
        { id: "r1", kind: "assessment-number", value: "1234.56.789.V.65", label: "VPB" },
      ],
    },
    "GET /api/threads/t1/chat": [],
  });
  const writeText = vi.fn(async () => {});
  Object.assign(navigator, { clipboard: { writeText } });
  render(<ThreadView id="t1" go={() => {}} />);
  expect(await screen.findByText("1234.56.789.V.65")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Copy assessment-number" }));
  expect(writeText).toHaveBeenCalledWith("1234.56.789.V.65");
  expect(await screen.findByText("Copied")).toBeTruthy();
});

test("moves a letter to another thread", async () => {
  const letter = {
    id: "i1",
    source: "upload",
    title: "aanslag.pdf",
    status: "accepted",
    received_at: "2026-12-01T10:00:00Z",
    thread_id: "t1",
    cover_sheet: {},
  };
  const calls = mockFetch({
    "GET /api/threads/t1": {
      thread,
      items: [letter],
      documents: [],
      deadlines: [],
      drafts: [],
      facts: [],
      contacts: [],
      references: [],
    },
    "GET /api/threads/t1/chat": [],
    "GET /api/threads": [
      { thread, items: 1, open_deadlines: 0, next_due: null },
      {
        thread: { ...thread, id: "t2", title: "GraphPolaris VPB 2025" },
        items: 0,
        open_deadlines: 0,
        next_due: null,
      },
    ],
    "POST /api/items/i1/move": { item: { ...letter, thread_id: "t2" } },
  });
  const go = vi.fn();
  render(<ThreadView id="t1" go={go} />);
  fireEvent.click(await screen.findByRole("button", { name: "Move to another thread" }));
  await screen.findByRole("option", { name: "GraphPolaris VPB 2025" });
  expect(screen.queryByRole("option", { name: "Triplex VPB 2025" })).toBeNull();
  fireEvent.change(screen.getByLabelText("Move to thread"), { target: { value: "t2" } });
  fireEvent.click(screen.getByRole("button", { name: "Move" }));
  await vi.waitFor(() => expect(go).toHaveBeenCalledWith("threads/t2"));
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ thread_id: "t2" });
});

test("adds and removes steps", async () => {
  const detail = {
    thread: { ...thread, checklist: [{ text: "File the objection", done: false }] },
    items: [],
    documents: [],
    deadlines: [],
    drafts: [],
    facts: [],
    contacts: [],
    references: [],
  };
  const calls = mockFetch({
    "GET /api/threads/t1": detail,
    "GET /api/threads/t1/chat": [],
    "PATCH /api/threads/t1": (body: unknown) => ({ ...thread, ...(body as object) }),
  });
  render(<ThreadView id="t1" go={() => {}} />);
  fireEvent.change(await screen.findByLabelText("New step"), {
    target: { value: "Call the adviser" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add step" }));
  fireEvent.click(screen.getByRole("button", { name: "Remove step: File the objection" }));
  await vi.waitFor(() => expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(2));
  const [add, remove] = calls.filter((c) => c.method === "PATCH").map((c) => c.body);
  expect(add).toEqual({
    checklist: [
      { text: "File the objection", done: false },
      { text: "Call the adviser", done: false },
    ],
  });
  expect(remove).toEqual({ checklist: [{ text: "Call the adviser", done: false }] });
});

test("saves notes and renames the thread", async () => {
  const calls = mockFetch({
    "GET /api/threads/t1": {
      thread: { ...thread, summary: "" },
      items: [],
      documents: [],
      deadlines: [],
      drafts: [],
      facts: [],
      contacts: [],
      references: [],
    },
    "GET /api/threads/t1/chat": [],
    "PATCH /api/threads/t1": (body: unknown) => ({ ...thread, ...(body as object) }),
  });
  render(<ThreadView id="t1" go={() => {}} />);
  fireEvent.change(await screen.findByRole("textbox", { name: "Notes" }), {
    target: { value: "Adviser says: object." },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save notes" }));
  fireEvent.click(screen.getByRole("button", { name: "Rename" }));
  fireEvent.change(screen.getByLabelText("Thread title"), { target: { value: "VPB 2025" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(2));
  expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
    { summary: "Adviser says: object." },
    { title: "VPB 2025" },
  ]);
});

test("marks a deadline done and adds one", async () => {
  const calls = mockFetch({
    "GET /api/threads/t1": {
      thread,
      items: [],
      documents: [],
      deadlines: [
        { id: "d1", title: "Pay VPB", due: "2099-01-31", thread_id: "t1", status: "open" },
      ],
      drafts: [],
      facts: [],
      contacts: [],
      references: [],
    },
    "GET /api/threads/t1/chat": [],
    "PATCH /api/deadlines/d1": {},
    "POST /api/deadlines": {},
  });
  render(<ThreadView id="t1" go={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Mark done: Pay VPB" }));
  fireEvent.change(screen.getByLabelText("New deadline"), { target: { value: "Send grounds" } });
  fireEvent.change(screen.getByLabelText("Due on"), { target: { value: "2099-02-15" } });
  fireEvent.click(screen.getByRole("button", { name: "Add deadline" }));
  await vi.waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "done" });
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({
    title: "Send grounds",
    due: "2099-02-15",
    thread_id: "t1",
  });
});
