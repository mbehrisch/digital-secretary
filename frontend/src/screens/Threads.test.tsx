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
