import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { usePrefersReducedMotion } from "./use-prefers-reduced-motion";

type ChangeListener = (event: MediaQueryListEvent) => void;

function installMatchMedia(initialMatches: boolean) {
  let matches = initialMatches;
  const listeners = new Set<ChangeListener>();
  const addEventListener = vi.fn(
    (type: string, listener: ChangeListener) => {
      if (type === "change") {
        listeners.add(listener);
      }
    },
  );
  const removeEventListener = vi.fn(
    (type: string, listener: ChangeListener) => {
      if (type === "change") {
        listeners.delete(listener);
      }
    },
  );
  const mediaQueryList = {
    get matches() {
      return matches;
    },
    media: "(prefers-reduced-motion: reduce)",
    onchange: null,
    addEventListener,
    removeEventListener,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  } as unknown as MediaQueryList;

  vi.stubGlobal("matchMedia", vi.fn(() => mediaQueryList));

  return {
    addEventListener,
    change(nextMatches: boolean) {
      matches = nextMatches;
      act(() => {
        const event = { matches } as MediaQueryListEvent;
        for (const listener of listeners) {
          listener(event);
        }
      });
    },
    listenerCount: () => listeners.size,
    removeEventListener,
  };
}

function MotionPreferenceProbe({ name }: { name: string }) {
  const reduceMotion = usePrefersReducedMotion();
  return (
    <output data-testid={name}>
      {reduceMotion ? "disabled" : "enabled"}
    </output>
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("usePrefersReducedMotion", () => {
  it("uses the initial media-query value for every consumer", () => {
    const media = installMatchMedia(true);

    render(
      <>
        <MotionPreferenceProbe name="first" />
        <MotionPreferenceProbe name="second" />
      </>,
    );

    expect(screen.getByTestId("first")).toHaveTextContent("disabled");
    expect(screen.getByTestId("second")).toHaveTextContent("disabled");
    expect(media.listenerCount()).toBe(2);
  });

  it("updates every consumer on change and removes every subscription on cleanup", () => {
    const media = installMatchMedia(false);
    const view = render(
      <>
        <MotionPreferenceProbe name="first" />
        <MotionPreferenceProbe name="second" />
      </>,
    );

    media.change(true);

    expect(screen.getByTestId("first")).toHaveTextContent("disabled");
    expect(screen.getByTestId("second")).toHaveTextContent("disabled");

    view.unmount();

    expect(media.removeEventListener).toHaveBeenCalledTimes(2);
    expect(media.listenerCount()).toBe(0);
  });
});
