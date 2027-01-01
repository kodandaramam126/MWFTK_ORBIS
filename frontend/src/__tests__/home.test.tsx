import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { App } from "../App";
import { MissionProvider } from "../providers/MissionProvider";
import { beside, ORDER, PLACES } from "../pages/Home/places";

class FakeWS { readyState = 0; send() {} close() {} }
(globalThis as any).WebSocket = FakeWS;
afterEach(cleanup);

function Where() { return <output data-testid="path">{useLocation().pathname}</output>; }
const mount = () => render(<MemoryRouter><MissionProvider><App /><Where /></MissionProvider></MemoryRouter>);
const title = () => screen.getByRole("heading", { level: 1 }).textContent;

describe("homepage (Earth = Protect, Mars = Simulate, Venus = Explore)", () => {
  it("starts on the Ground Station with the other two places beside it", () => {
    mount();
    expect(title()).toBe("PROTECT");
    expect(screen.getByRole("button", { name: "Show simulate" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Show explore" })).toBeTruthy();
    expect(document.querySelectorAll(".planet")).toHaveLength(2);
  });

  it("the two side planets are always the ones not featured", () => {
    expect(ORDER).toHaveLength(3);
    for (const k of ORDER) { expect(beside(k)).toHaveLength(2); expect(beside(k)).not.toContain(k); }
    expect(new Set(ORDER.map((k) => PLACES[k].route)).size).toBe(3);
  });

  it("choosing a planet changes the title, the text and the button", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Show simulate" }));
    expect(title()).toBe("SIMULATE");
    expect(screen.getByRole("link", { name: "OPEN SIMULATOR" }).getAttribute("href")).toBe("/simulator");
    expect(screen.getByRole("button", { name: "Show protect" })).toBeTruthy();
  });

  it("fetches one film at first, and another only when it is wanted", () => {
    mount();
    expect(document.querySelectorAll("video")).toHaveLength(1);
    fireEvent.pointerEnter(screen.getByRole("button", { name: "Show explore" }));
    expect(document.querySelectorAll("video")).toHaveLength(2);
    expect(title()).toBe("PROTECT");
  });

  it.each([["OPEN GROUND STATION", "/ground-station"], ["Simulator", "/simulator"], ["Ground Station", "/ground-station"]])(
    "%s navigates even without media", async (name, path) => {
      mount();
      for (const v of document.querySelectorAll("video, .sky img, .planet img")) fireEvent.error(v);
      fireEvent.click(screen.getByRole("link", { name }));
      await waitFor(() => expect(screen.getByTestId("path").textContent).toBe(path), { timeout: 2500 });
    });

  it("About and Status open, and Escape closes them", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "About" }));
    expect(screen.getByRole("dialog").textContent).toContain("No real spacecraft is ever commanded");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Status" }));
    expect(screen.getByRole("dialog").textContent).toContain("connecting"); // the real state, not a made-up one
  });

  it("nothing of the supplied course template is left", () => {
    mount();
    expect(document.body.textContent).not.toMatch(/enroll|tution|course|early bird|spaceedu/i);
  });

  it("leaves nothing behind when leaving the homepage", async () => {
    mount();
    fireEvent.click(screen.getByRole("link", { name: "OPEN GROUND STATION" }));
    await waitFor(() => expect(document.querySelector(".vy")).toBeNull(), { timeout: 2500 });
    expect(document.body.className).toBe("");
  });
});
