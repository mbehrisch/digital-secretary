import { fireEvent, render, screen } from "@testing-library/react";
import { mockFetch } from "../testing";
import { Search, SearchBox } from "./Search";

test("the search box opens the results for the text", () => {
  const go = vi.fn();
  render(<SearchBox go={go} initial="" />);
  const box = screen.getByRole("searchbox", { name: "Search letters and threads" });
  fireEvent.change(box, { target: { value: "  1234.56/7 " } });
  fireEvent.submit(box);
  expect(go).toHaveBeenCalledWith("search/1234.56%2F7");
});

test("shows letters and threads and opens their thread", async () => {
  const calls = mockFetch({
    "GET /api/search?q=VPB%202025": {
      letters: [
        {
          item_id: "i1",
          title: "aanslag.pdf",
          received_at: "2026-12-01T10:00:00Z",
          status: "accepted",
          sender: "Belastingdienst",
          summary: "Provisional assessment VPB 2025.",
          thread_id: "t1",
          thread_title: "Triplex VPB 2025",
        },
      ],
      threads: [{ id: "t1", title: "Triplex VPB 2025", module: "taxes", status: "open" }],
      more: false,
    },
  });
  const go = vi.fn();
  render(<Search q="VPB 2025" go={go} />);
  fireEvent.click(await screen.findByRole("button", { name: "aanslag.pdf" }));
  expect(go).toHaveBeenCalledWith("threads/t1");
  expect(screen.getByText("Provisional assessment VPB 2025.")).toBeTruthy();
  expect(calls[0].path).toBe("/api/search?q=VPB%202025");
});
