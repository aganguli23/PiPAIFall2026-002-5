// Who to call: brokers are listed in rank order, each with a call button that is recorded, the website when there is no phone,
// and nothing on the page is sponsored: the list is merit only. (Ali's tests, matched to the current broker cards.)
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Professionals from "../src/pages/Professionals.jsx";

const post = vi.fn(() => Promise.resolve({}));
const broker = (firm, extra = {}) => ({ broker_firm: firm, why: "Sold a site 0.4 mi away", address: "1 Sample St",
  sale_price: 3000000, reason: "0.4 mi away", source_url: "https://example.com/a", website: `https://${firm.toLowerCase()}.example`, ...extra });
const data = { brokers: [broker("Alpha", { phone: "(212) 555-0100" }), broker("Beta", { phone: "(718) 555-0199" }), broker("Gamma")],
  auction: null, appraisers: [], environmental: [], env_signals: [], oer_nearby: [] };
vi.mock("../src/api.js", async (orig) => ({ ...(await orig()), api: { get: () => Promise.resolve(data), post: (...a) => post(...a) } }));

describe("Who to call: brokers", () => {
  beforeEach(() => post.mockClear());

  it("lists the brokers in rank order and says no one can pay to be shown", async () => {
    render(<Professionals vid={7} />);
    const items = await screen.findAllByRole("listitem");
    expect(items.slice(0, 3).map((li) => li.querySelector("b").textContent)).toEqual(["Alpha", "Beta", "Gamma"]);
    expect(screen.queryByText(/Sponsored/)).toBeNull();
    expect(screen.getByText(/No broker can pay to be shown or moved up/)).toBeInTheDocument();
  });

  it("calls a broker with a phone, and records the call", async () => {
    render(<Professionals vid={7} />);
    const call = await screen.findByRole("link", { name: "Call Alpha, (212) 555-0100" });
    expect(call).toHaveAttribute("href", "tel:+12125550100");
    call.addEventListener("click", (e) => e.preventDefault());   // jsdom cannot follow tel: links
    await userEvent.click(call);
    expect(post).toHaveBeenCalledWith("/valuations/7/broker-click", { firm: "Alpha", event: "call" });
  });

  it("offers the website as the main button when there is no phone on record", async () => {
    render(<Professionals vid={7} />);
    await screen.findByText("Gamma");
    const site = screen.getByText("Gamma").closest("li").querySelector("a.button");
    expect(site).toHaveAttribute("href", "https://gamma.example");
    expect(site).toHaveClass("primary");
  });
});
