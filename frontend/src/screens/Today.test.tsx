import { render, screen } from "@testing-library/react";
import { mockFetch } from "../testing";
import { Today } from "./Today";

test("shows what needs attention and how well Claude read", async () => {
  mockFetch({
    "GET /api/today": {
      overdue: [],
      due_soon: [
        {
          deadline: {
            id: "d1",
            title: "Pay VPB",
            due: "2099-01-31",
            thread_id: "t1",
            status: "open",
          },
          thread_title: "Triplex VPB 2025",
        },
      ],
      inbox: { to_check: 2, being_read: 0, failed: 0 },
      approvals: [],
      to_export: [],
      month_cost_usd: 1.5,
      monthly_budget_usd: 50,
      last_backup: null,
    },
    "GET /api/stats/reading?days=30": {
      received: 20,
      accepted: 19,
      accepted_unchanged: 18,
      rejected: 1,
      failed: 0,
      waiting: 0,
      corrections: { deadlines: 1 },
      cost_usd: 1.2,
    },
  });
  render(<Today go={() => {}} />);
  expect(await screen.findByText("2 letters to check")).toBeTruthy();
  expect(screen.getByText("Pay VPB")).toBeTruthy();
  expect(await screen.findByText("18 of 19")).toBeTruthy();
  expect(screen.getByText("You corrected: deadlines 1×")).toBeTruthy();
});

test("warns near the budget and when the backup is late", async () => {
  mockFetch({
    "GET /api/today": {
      overdue: [],
      due_soon: [],
      inbox: { to_check: 0, being_read: 0, failed: 0 },
      approvals: [],
      to_export: [],
      month_cost_usd: 45,
      monthly_budget_usd: 50,
      last_backup: "2026-01-01",
    },
    "GET /api/stats/reading?days=30": { received: 0 },
  });
  render(<Today go={() => {}} />);
  expect(await screen.findByText(/used 90% of this/)).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("The last backup was on 1 Jan 2026");
});
