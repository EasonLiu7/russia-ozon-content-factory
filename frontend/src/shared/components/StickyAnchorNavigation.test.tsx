import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StickyAnchorNavigation } from "./StickyAnchorNavigation";

const items = [
  { id: "overview", label: "概览" },
  { id: "delivery", label: "交付要求" },
] as const;

function Sections() {
  return (
    <>
      <section id="overview">概览正文</section>
      <section id="delivery">交付正文</section>
    </>
  );
}

afterEach(() => {
  window.history.replaceState(null, "", window.location.pathname);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("StickyAnchorNavigation", () => {
  it("uses the current hash and exposes natural keyboard-accessible anchors", async () => {
    window.history.replaceState(null, "", "#delivery");
    const user = userEvent.setup();

    render(
      <>
        <StickyAnchorNavigation ariaLabel="需求目录" items={items} />
        <Sections />
      </>,
    );

    const overview = screen.getByRole("link", { name: "概览" });
    const delivery = screen.getByRole("link", { name: "交付要求" });
    expect(overview).toHaveAttribute("href", "#overview");
    expect(delivery).toHaveAttribute("href", "#delivery");
    expect(delivery).toHaveAttribute("aria-current", "location");

    await user.tab();
    expect(overview).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(overview).toHaveAttribute("aria-current", "location");
  });

  it("tracks the visible section with IntersectionObserver", () => {
    let callback: IntersectionObserverCallback | undefined;
    const observe = vi.fn();
    const disconnect = vi.fn();
    class Observer {
      constructor(nextCallback: IntersectionObserverCallback) {
        callback = nextCallback;
      }
      observe = observe;
      disconnect = disconnect;
      unobserve = vi.fn();
      takeRecords = vi.fn(() => []);
      root = null;
      rootMargin = "";
      thresholds = [];
    }
    vi.stubGlobal("IntersectionObserver", Observer);

    render(
      <>
        <StickyAnchorNavigation ariaLabel="需求目录" items={items} />
        <Sections />
      </>,
    );

    const deliverySection = document.getElementById("delivery");
    expect(observe).toHaveBeenCalledTimes(2);
    expect(deliverySection).not.toBeNull();
    act(() => {
      callback?.(
        [
          {
            boundingClientRect: deliverySection!.getBoundingClientRect(),
            intersectionRatio: 0.8,
            intersectionRect: deliverySection!.getBoundingClientRect(),
            isIntersecting: true,
            rootBounds: null,
            target: deliverySection!,
            time: 0,
          },
        ],
        {} as IntersectionObserver,
      );
    });

    expect(screen.getByRole("link", { name: "交付要求" })).toHaveAttribute(
      "aria-current",
      "location",
    );
    expect(disconnect).not.toHaveBeenCalled();
  });

  it("falls back to scroll position when IntersectionObserver is unavailable", () => {
    vi.stubGlobal("IntersectionObserver", undefined);

    render(
      <>
        <StickyAnchorNavigation ariaLabel="需求目录" items={items} />
        <Sections />
      </>,
    );

    const overviewSection = document.getElementById("overview")!;
    const deliverySection = document.getElementById("delivery")!;
    vi.spyOn(overviewSection, "getBoundingClientRect").mockReturnValue({
      bottom: -200,
      height: 100,
      left: 0,
      right: 100,
      top: -300,
      width: 100,
      x: 0,
      y: -300,
      toJSON: () => ({}),
    });
    vi.spyOn(deliverySection, "getBoundingClientRect").mockReturnValue({
      bottom: 260,
      height: 100,
      left: 0,
      right: 100,
      top: 160,
      width: 100,
      x: 0,
      y: 160,
      toJSON: () => ({}),
    });

    act(() => window.dispatchEvent(new Event("scroll")));

    expect(screen.getByRole("link", { name: "交付要求" })).toHaveAttribute(
      "aria-current",
      "location",
    );
  });
});
