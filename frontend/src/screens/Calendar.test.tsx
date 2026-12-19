import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { todayIso } from "../util";
import { mockFetch } from "../testing";
import { Calendar, monthGrid } from "./Calendar";

test("the month grid starts on a Monday and covers the month", () => {
  const grid = monthGrid(new Date(2027, 0, 1)); // Friday 1 January 2027
  expect(grid).toHaveLength(42);
  expect(grid[0].getDay()).toBe(1);
  expect(todayIso(grid[0])).toBe("2026-12-28");
  expect(grid.some((d) => todayIso(d) === "2027-01-31")).toBe(true);
});

test("shows deadlines and marks one done", async () => {
  const due = todayIso();
  const row = {
    deadline: {
      id: "dl1",
      title: "Pay VPB",
      due,
      thread_id: "t1",
      status: "open",
      source_document_id: null,
    },
    thread_title: "Triplex VPB 2025",
  };
  const calls = mockFetch({
    "GET /api/deadlines*": [row],
    "PATCH /api/deadlines/dl1": { ...row.deadline, status: "done" },
  });
  render(<Calendar go={() => {}} />);
  expect(await screen.findByRole("button", { name: "Pay VPB" })).toBeTruthy();
  fireEvent.click(screen.getByRole("checkbox"));
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ status: "done" });
});
