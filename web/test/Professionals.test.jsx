// Who to call: the first earned broker is marked as the best match, and each broker has a call (or contact) button.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Professionals from "../src/pages/Professionals.jsx";

const post = vi.fn(() => Promise.resolve({}));
const broker = (firm, extra = {}) => ({ broker_firm: firm, why: "4 site sales on record within 3 miles of you", address: "1 Sample St",
  sale_price: 3000000, reason: "0.4 mi away", source_url: "https://example.com/a", website: `https://${firm.toLowerCase()}.example`, ...extra });
const data = { brokers: [broker("Alpha", { phone: "(212) 555-0100" }), broker("Beta", { phone: "(718) 555-0199" }), broker("Gamma")],
  sponsored: null, appraisers: [], environmental: [], env_signals: [], oer_nearby: [] };
vi.mock("../src/api.js", async (orig) => ({ ...(await orig()), api: { get: () => Promise.resolve(data), post: (...a) => post(...a) } }));

describe("Who to call: brokers", () => {
  beforeEach(() => post.mockClear());

  it("marks only the first broker as the best match", async () => {
    render(<Professionals vid={7} />);
    expect(await screen.findAllByText("Best match for your site")).toHaveLength(1);
    expect(screen.getByText("1. Alpha").closest("li")).toHaveClass("top");
    expect(screen.getByText("2. Beta").closest("li")).not.toHaveClass("top");
  });

  it("calls a broker with a phone, and records the call", async () => {
    render(<Professionals vid={7} />);
    const call = await screen.findByRole("link", { name: "Call Alpha at (212) 555-0100" });
    expect(call).toHaveAttribute("href", "tel:2125550100");
    expect(call).toHaveClass("primary");
    expect(screen.getByRole("link", { name: "Call Beta at (718) 555-0199" })).toHaveClass("secondary");
    call.addEventListener("click", (e) => e.preventDefault());   // jsdom cannot follow tel: links
    await userEvent.click(call);
    expect(post).toHaveBeenCalledWith("/valuations/7/broker-click", { firm: "Alpha", event: "call" });
  });

  it("offers the website when there is no phone on record", async () => {
    render(<Professionals vid={7} />);
    expect(await screen.findByRole("link", { name: "Contact Gamma" })).toHaveAttribute("href", "https://gamma.example");
  });
});
