// The "What you would keep" card on the results page: starts at the asking price or the estimate, and updates as inputs change.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { NetProceeds } from "../src/pages/Results.jsx";

vi.mock("leaflet", () => ({ default: {} }));

describe("NetProceeds", () => {
  it("starts at the estimate with a 3% commission", () => {
    render(<NetProceeds estimate={10_000_000} asking={0} />);
    // 10M - 262,500 NYC - 65,000 NYS - 300,000 commission
    expect(screen.getByTestId("net-proceeds")).toHaveTextContent("$9,372,500");
    expect(screen.getByText("NYC transfer tax (2.625%)")).toBeInTheDocument();
    expect(screen.getByText("NYS transfer tax (0.65%)")).toBeInTheDocument();
  });

  it("starts at the asking price when there is one, and follows edits", async () => {
    render(<NetProceeds estimate={10_000_000} asking={1_000_000} />);
    expect(screen.getByLabelText("Sale price")).toHaveValue("1,000,000");
    expect(screen.getByText("NYS transfer tax (0.4%)")).toBeInTheDocument();
    const c = screen.getByLabelText("Broker commission");
    await userEvent.clear(c);
    await userEvent.type(c, "0");
    await userEvent.type(screen.getByLabelText("Other costs"), "10000");
    // 1M - 26,250 - 4,000 - 0 - 10,000
    expect(screen.getByTestId("net-proceeds")).toHaveTextContent("$959,750");
  });
});
