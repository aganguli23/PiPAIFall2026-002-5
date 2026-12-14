import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import Compare from "../src/pages/Compare.jsx";

const lot = (id, label, fee, bsf) => ({ id, engine: "devsite", structure: "fee", value: fee, created_at: "2026-12-01",
  subject: { label, bsf, lotarea: bsf / 4, bldgarea: 0 }, siblings: [{ id, structure: "fee", value: fee, value_low: fee * 0.8, value_high: fee * 1.2 }] });
const data = { 1: lot(1, "12 Main St", 1000000, 10000), 2: lot(2, "40 Oak Ave", 3000000, 20000) };
vi.mock("../src/api.js", async (orig) => ({ ...(await orig()), api: { get: (p) => Promise.resolve(data[p.split("/").pop()]) } }));

describe("Compare lots", () => {
  it("puts the lots side by side and bolds the highest value", async () => {
    render(<MemoryRouter initialEntries={["/compare?ids=1,2"]}><Routes><Route path="/compare" element={<Compare />} /></Routes></MemoryRouter>);
    expect(await screen.findByRole("link", { name: "12 Main St" })).toHaveAttribute("href", "/results/1");
    expect(screen.getByRole("link", { name: "$3,000,000" })).toHaveClass("best");
    expect(screen.getByRole("link", { name: "$1,000,000" })).not.toHaveClass("best");
    expect(screen.getByText("$150")).toBeInTheDocument();   // land $ per buildable SF for the second lot
  });

  it("asks for at least two lots", () => {
    render(<MemoryRouter initialEntries={["/compare?ids=1"]}><Routes><Route path="/compare" element={<Compare />} /></Routes></MemoryRouter>);
    expect(screen.getByText(/Tick two to four lots/)).toBeInTheDocument();
  });
});
