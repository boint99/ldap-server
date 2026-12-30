import { describe, it, expect } from "vitest";
import { statusLabel } from "./passwordExpiry";

describe("statusLabel", () => {
  it("never → Không hết hạn", () => {
    expect(statusLabel("never", null)).toEqual({ text: "Không hết hạn", color: "default" });
  });

  it("must_change → Phải đổi lần đầu", () => {
    expect(statusLabel("must_change", null).color).toBe("orange");
  });

  it("daysLeft null → —", () => {
    expect(statusLabel("active", null).text).toBe("—");
  });

  it("đã hết hạn (âm) → đỏ", () => {
    const r = statusLabel("active", -3);
    expect(r.color).toBe("red");
    expect(r.text).toMatch(/hết hạn/);
  });

  it("sắp hết hạn (<=14) → gold", () => {
    expect(statusLabel("active", 10)).toEqual({ text: "Còn 10 ngày", color: "gold" });
  });

  it("còn nhiều ngày → green", () => {
    expect(statusLabel("active", 40).color).toBe("green");
  });
});
