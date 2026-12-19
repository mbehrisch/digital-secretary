import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { mockFetch } from "../testing";
import { Modules } from "./Modules";

const taxes = {
  id: "taxes",
  name: "Taxes and government",
  description: "",
  doc_types: [],
  thread_templates: [
    { id: "taxes.objection", name: "Objection", title: "", checklist: ["a", "b"], doc_types: [] },
  ],
  calendar_rules: [
    {
      id: "taxes.vat-return",
      name: "VAT return",
      title: "VAT {period}",
      repeat: "quarterly",
      for_kinds: ["company"],
      description: "Quarterly.",
    },
  ],
};

test("switches a recurring deadline on for one company", async () => {
  const calls = mockFetch({
    "GET /api/modules": [taxes],
    "GET /api/entities": [
      { id: "e1", name: "Triplex Analytics B.V.", kind: "company", calendar_rules: [] },
      { id: "e2", name: "Michael", kind: "person", calendar_rules: [] },
    ],
    "PUT /api/entities/e1/rules": { entity: {}, deadlines_made: [{}] },
  });
  render(<Modules />);
  const box = await screen.findByLabelText("VAT return for Triplex Analytics B.V.");
  expect(screen.queryByLabelText("VAT return for Michael")).toBeNull(); // companies only
  fireEvent.click(box);
  await screen.findByText("Added 1 deadline to the calendar.");
  await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
  expect(calls.find((c) => c.method === "PUT")!.body).toEqual({
    calendar_rules: ["taxes.vat-return"],
  });
  expect(screen.getByText("Objection")).toBeTruthy();
});
