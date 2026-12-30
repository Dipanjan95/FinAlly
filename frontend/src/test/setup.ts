import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { FakeEventSource } from "./fakes";

// Things browsers have and jsdom does not
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    disconnect() {}
  },
);
vi.stubGlobal("matchMedia", () => ({
  matches: true,
  addEventListener: () => {},
  removeEventListener: () => {},
}));
Element.prototype.scrollIntoView = () => {};
// Charts draw nothing until their container has a size
Object.defineProperty(Element.prototype, "clientWidth", { value: 600 });
Object.defineProperty(Element.prototype, "clientHeight", { value: 300 });

beforeEach(() => {
  FakeEventSource.latest = null;
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
