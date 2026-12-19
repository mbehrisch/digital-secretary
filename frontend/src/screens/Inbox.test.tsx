import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ItemView } from "../api";
import { mockFetch } from "../testing";
import { Inbox } from "./Inbox";

const proposed: ItemView = {
  cost_usd: 0.042,
  documents: [
    {
      id: "d1",
      filename: "aanslag.pdf",
      mime_type: "application/pdf",
      doc_type: null,
      sender: null,
      doc_date: null,
      item_id: "i1",
      created_at: "2026-12-19T08:00:00Z",
    },
  ],
  item: {
    id: "i1",
    source: "upload",
    title: "VPB 2025 provisional assessment",
    status: "proposed",
    received_at: "2026-12-19T08:00:00Z",
    thread_id: null,
    sender: null,
    proposed_module: "taxes",
    proposed_thread_id: null,
    proposed_thread_title: "Triplex VPB 2025",
    proposed_entity_id: "e1",
    attempts: 1,
    error: null,
    cover_sheet: {
      title: "VPB 2025 provisional assessment",
      module: "taxes",
      doc_type: "taxes.assessment",
      summary: "A provisional assessment for 2025.",
      action_needed: "Pay before 31 January 2027.",
      sender_organisation: "Belastingdienst",
      sender_name: null,
      doc_date: "2026-12-12",
      confidence: 0.93,
      warnings: [],
      amounts: [{ label: "To pay", amount: 1200.5, currency: "EUR" }],
      references: [{ kind: "assessment-number", value: "1234.56.789", label: "VPB 2025" }],
      deadlines: [
        {
          title: "Pay VPB",
          due: "2027-01-31",
          kind: "payment",
          source_quote: "Betaal voor 31 januari",
        },
      ],
      reader: {
        model: "claude-opus-5-5",
        prompt_version: "read.v1",
        read_at: "2026-12-19T08:01:00Z",
        notes: [],
      },
    },
  },
};

const ctx = {
  "GET /api/threads": [],
  "GET /api/entities": [{ id: "e1", name: "Triplex Analytics B.V.", kind: "company" }],
  "GET /api/modules": [
    {
      id: "general",
      name: "General",
      description: "",
      doc_types: [{ id: "general.letter", name: "Letter", description: "" }],
    },
    {
      id: "taxes",
      name: "Taxes and government",
      description: "",
      doc_types: [{ id: "taxes.assessment", name: "Assessment (aanslag)", description: "" }],
    },
  ],
  "GET /api/items?status=new,processing": [],
};

test("reviews a proposal and accepts it with the edited values", async () => {
  const calls = mockFetch({
    ...ctx,
    "GET /api/items?status=proposed,failed": [proposed],
    "POST /api/items/i1/accept": (body: unknown) => ({
      ...proposed,
      item: { ...proposed.item, status: "accepted", thread_id: "t1" },
      body,
    }),
  });
  render(<Inbox go={() => {}} />);

  const card = await screen.findByRole("button", { name: "VPB 2025 provisional assessment" });
  expect(screen.getByText("93% sure")).toBeTruthy();
  expect(screen.getByText("→ New thread: Triplex VPB 2025")).toBeTruthy();
  fireEvent.click(card);

  const review = await screen.findByRole("complementary");
  expect(within(review).getByText("Pay before 31 January 2027.")).toBeTruthy();
  expect(within(review).getByRole("link", { name: "aanslag.pdf" }).getAttribute("href")).toBe(
    "/api/documents/d1/original",
  );
  fireEvent.change(within(review).getByLabelText("What"), { target: { value: "Pay VPB 2025" } });
  fireEvent.click(within(review).getByRole("button", { name: "Accept and file" }));

  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  const sent = calls.find((c) => c.method === "POST")!.body as Record<string, unknown>;
  expect(sent).toMatchObject({
    new_thread_title: "Triplex VPB 2025",
    module: "taxes",
    entity_id: "e1",
    doc_type: "taxes.assessment",
    doc_date: "2026-12-12",
    sender_organisation: "Belastingdienst",
    deadlines: [{ title: "Pay VPB 2025", due: "2027-01-31", kind: "payment" }],
    references: [{ kind: "assessment-number", value: "1234.56.789", label: "VPB 2025" }],
  });
  expect(sent.thread_id).toBeUndefined();
});

test("shows failures and offers to read again", async () => {
  const failed = {
    ...proposed,
    item: {
      ...proposed.item,
      status: "failed" as const,
      error: "the model declined",
      cover_sheet: {},
    },
  };
  const calls = mockFetch({
    ...ctx,
    "GET /api/items?status=proposed,failed": [failed],
    "POST /api/items/i1/retry": { ...failed, item: { ...failed.item, status: "new" } },
  });
  render(<Inbox go={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "VPB 2025 provisional assessment" }));
  const review = await screen.findByRole("complementary");
  fireEvent.click(within(review).getByRole("button", { name: "Read again" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/api/items/i1/retry")).toBe(true));
});

test("opens on one letter from a link, in its tab", async () => {
  const failed = { ...proposed, item: { ...proposed.item, status: "rejected" as const } };
  mockFetch({
    ...ctx,
    "GET /api/items/i1": failed,
    "GET /api/items?status=proposed,failed": [],
    "GET /api/items?status=rejected": [failed],
  });
  render(<Inbox go={() => {}} open="i1" />);
  await waitFor(() =>
    expect(screen.getByRole("tab", { name: "Rejected" }).getAttribute("aria-selected")).toBe(
      "true",
    ),
  );
  expect(await screen.findByRole("complementary")).toBeTruthy();
});
