// The results page tabs: which tabs a valuation gets, ?tab= in the link, clicks and the arrow keys.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Results from "../src/pages/Results.jsx";

const get = vi.fn();
vi.mock("../src/api.js", async (orig) => ({ ...(await orig()), api: { get: (p) => get(p), post: vi.fn(), url: (p) => p } }));
vi.mock("leaflet", () => {   // jsdom cannot draw a map
  const layer = { addTo: () => layer, bindTooltip: () => layer, bindPopup: () => layer };
  const map = { setView: () => map, fitBounds: () => map, remove: () => {} };
  return { default: { map: () => map, tileLayer: () => layer, circleMarker: () => layer, marker: () => layer } };
});

const valuation = (over = {}) => ({
  id: 1, engine: "devsite", structure: "ground_lease", value: 500000, value_low: 400000, value_high: 600000, confidence: 0.7,
  created_at: "2026-12-01", subject: { label: "12 Main St", lat: 40.7, lon: -74 }, inputs: {}, comps: [],
  explanation: { unit: "per_year", steps: [{ key: "result", label: "Value", unit: "$", value: 500000 }], structure_comps: [] },
  ...over,
});

function Where() {
  const l = useLocation();
  return <div data-testid="where">{l.pathname + l.search}</div>;
}

function open(url, v = valuation(), id = "1") {
  get.mockImplementation((p) => (p === `/valuations/${id}` ? Promise.resolve(v) : Promise.resolve(null)));   // history and Who to call stay loading
  render(
    <MemoryRouter initialEntries={[url]}>
      <Routes><Route path="/results/:vid" element={<><Results /><Where /></>} /></Routes>
    </MemoryRouter>,
  );
}

const names = () => screen.getAllByRole("tab").map((t) => t.textContent);
const selected = () => screen.getByRole("tab", { selected: true }).textContent;

describe("Results tabs", () => {
  beforeEach(() => get.mockReset());

  it("shows every section's tab for a ground lease, opening on the first", async () => {
    open("/results/1");
    await screen.findByRole("tablist");
    expect(names()).toEqual(["Overview", "Value history", "Who to call", "How we got here", "Comps", "Nearby deals", "Your lot"]);
    expect(selected()).toBe("Overview");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("id", "panel-overview");
  });

  it("has no Nearby deals tab for a land sale", async () => {
    open("/results/1", valuation({ structure: "fee", explanation: { unit: "total", steps: [] } }));
    await screen.findByRole("tablist");
    expect(names()).not.toContain("Nearby deals");
    expect(names()).not.toContain("How we got here");   // no steps, no tab
  });

  it("calls the first tab Your options when the three options are shown", async () => {
    open("/results/1", valuation({ siblings: [{ id: 1, structure: "fee" }, { id: 2, structure: "ground_lease" }] }));
    expect(await screen.findByRole("tab", { name: "Your options" })).toHaveAttribute("aria-selected", "true");
  });

  it("opens the tab named in ?tab= and ignores an unknown one", async () => {
    open("/results/1?tab=comps");
    await screen.findByRole("tablist");
    expect(selected()).toBe("Comps");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("id", "panel-comps");
  });

  it("falls back to the first tab for an unknown ?tab=", async () => {
    open("/results/1?tab=nope");
    await screen.findByRole("tablist");
    expect(selected()).toBe("Overview");
  });

  it("keeps the clicked tab in the link, and drops ?tab= for the first tab", async () => {
    open("/results/1");
    await userEvent.click(await screen.findByRole("tab", { name: "Your lot" }));
    expect(selected()).toBe("Your lot");
    expect(screen.getByTestId("where")).toHaveTextContent("/results/1?tab=lot");
    await userEvent.click(screen.getByRole("tab", { name: "Overview" }));
    expect(screen.getByTestId("where")).toHaveTextContent(/^\/results\/1$/);
  });

  it("moves between tabs with the arrow keys, Home and End, wrapping at the ends", async () => {
    open("/results/1");
    const first = await screen.findByRole("tab", { name: "Overview" });
    first.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(selected()).toBe("Value history");
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Value history" }));
    await userEvent.keyboard("{End}");
    expect(selected()).toBe("Your lot");
    await userEvent.keyboard("{ArrowRight}");
    expect(selected()).toBe("Overview");
    await userEvent.keyboard("{ArrowLeft}");
    expect(selected()).toBe("Your lot");
    await userEvent.keyboard("{Home}");
    expect(selected()).toBe("Overview");
  });

  it("keeps only the open tab in the Tab key order", async () => {
    open("/results/1?tab=how");
    await screen.findByRole("tablist");
    const order = screen.getAllByRole("tab").map((t) => t.tabIndex);
    expect(order.filter((i) => i === 0)).toHaveLength(1);
    expect(screen.getByRole("tab", { name: "How we got here" })).toHaveAttribute("tabindex", "0");
  });
});

describe("What if the zoning changed", () => {
  beforeEach(() => get.mockReset());

  it("re-prices every option at the FAR on the slider", async () => {
    open("/results/1", valuation({ structure: "fee", value: 800000, explanation: { unit: "total", steps: [] },
      subject: { label: "12 Main St", lotarea: 2000, bsf: 8000, bldgarea: 3000 },
      siblings: [{ id: 1, structure: "fee", value: 800000, unit: "total" }, { id: 2, structure: "air_rights", value: 250000, unit: "total" }] }));
    const slider = await screen.findByRole("slider", { name: "Max FAR" });
    expect(slider).toHaveValue("4");
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(slider, { target: { value: "6" } });
    expect(screen.getByText("$1,200,000")).toBeInTheDocument();
    expect(screen.getByText("$450,000")).toBeInTheDocument();
    expect(screen.getByText("+$400,000 vs today")).toBeInTheDocument();
  });
});

describe("A $0 value", () => {
  beforeEach(() => get.mockReset());

  it("says why air rights are $0 and links to the land sale", async () => {
    open("/results/3", valuation({ id: 3, structure: "air_rights", value: 0, value_low: 0, value_high: 0, explanation: { unit: "total", steps: [] },
      subject: { label: "12 Main St", bsf: 10000, bldgarea: 12000 },
      siblings: [{ id: 1, structure: "fee", value: 2000000, unit: "total" }, { id: 3, structure: "air_rights", value: 0 }] }), "3");
    expect(await screen.findByText(/12,000 SF built of 10,000 buildable SF/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Land sale $2,000,000" })).toHaveAttribute("href", "/results/1");
    expect(screen.queryByText(/Likely range/)).not.toBeInTheDocument();
  });
});
