import { fireEvent, render, screen } from "@testing-library/react";
import { mockFetch } from "../testing";
import { Threads } from "./Threads";

const summary = (id: string, title: string, entity_id: string | null, module = "taxes") => ({
  thread: {
    id,
    title,
    module,
    entity_id,
    status: "open",
    template: null,
    checklist: [],
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
  },
  items: 1,
  open_deadlines: 0,
  next_due: null,
});

test("filters threads by company or person and by module", async () => {
  mockFetch({
    "GET /api/threads?status=open": [
      summary("t1", "Triplex VPB 2025", "e1"),
      summary("t2", "GraphPolaris accounts 2025", "e2", "company-admin"),
      summary("t3", "Loose matter", null, "general"),
    ],
    "GET /api/modules": [
      { id: "taxes", name: "Taxes and government" },
      { id: "company-admin", name: "Company admin" },
    ],
    "GET /api/entities": [
      { id: "e1", name: "Triplex Analytics B.V.", kind: "company" },
      { id: "e2", name: "GraphPolaris BV", kind: "company" },
    ],
  });
  render(<Threads go={() => {}} />);
  expect(await screen.findByText("Loose matter")).toBeTruthy();
  await screen.findByRole("option", { name: "GraphPolaris BV" });
  fireEvent.change(screen.getByLabelText("For"), { target: { value: "e2" } });
  expect(screen.queryByText("Triplex VPB 2025")).toBeNull();
  expect(screen.getByText("GraphPolaris accounts 2025")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("For"), { target: { value: "" } });
  fireEvent.change(screen.getByLabelText("Module"), { target: { value: "taxes" } });
  expect(screen.getByText("Triplex VPB 2025")).toBeTruthy();
  expect(screen.queryByText("Loose matter")).toBeNull();
});
