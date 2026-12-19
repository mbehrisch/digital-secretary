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
