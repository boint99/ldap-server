import { describe, it, expect } from "vitest";
import { validatePw, strength, generatePassword } from "./validators";

describe("validatePw", () => {
  it("từ chối mật khẩu quá ngắn", () => {
    expect(validatePw("Ab1@", "user")).toMatch(/ít nhất 8/);
  });

  it("từ chối chuỗi yếu phổ biến", () => {
    expect(validatePw("Xq!password9", "user")).toMatch(/dễ đoán/);
  });

  it("từ chối chuỗi liên tiếp (không nằm trong danh sách yếu)", () => {
    expect(validatePw("Zq!wxyzAb9", "user")).toMatch(/liên tiếp/);
  });

  it("từ chối khi chứa tên đăng nhập", () => {
    expect(validatePw("Nguyenvana@2025X", "nguyenvana")).toMatch(/tên đăng nhập/);
  });

  it("từ chối khi thiếu nhóm ký tự", () => {
    expect(validatePw("Xmzqkptr9", "user")).toMatch(/ký tự đặc biệt/);
  });

  it("chấp nhận mật khẩu mạnh hợp lệ", () => {
    expect(validatePw("Qz!9Kx#7Lm2", "trietlm1")).toBeNull();
  });

  it("đồng bộ với backend: cùng kết luận hợp lệ/không", () => {
    // mirror security.validate_password của BE
    expect(validatePw("password1", "u")).not.toBeNull();
    expect(validatePw("Tr!etLm92Kx", "u")).toBeNull();
  });
});

describe("strength", () => {
  it("rỗng = 0", () => expect(strength("")).toBe(0));
  it("yếu < mạnh", () => {
    expect(strength("abcdefgh")).toBeLessThan(strength("Qz!9Kx#7Lm2aaa"));
  });
  it("tối đa là 4", () => {
    expect(strength("Qz!9Kx#7Lm2VeryLong")).toBeLessThanOrEqual(4);
  });
});

describe("generatePassword", () => {
  it("sinh mật khẩu LUÔN hợp lệ với validatePw", () => {
    for (let i = 0; i < 25; i++) {
      const pw = generatePassword("nguyenvana", 12);
      expect(validatePw(pw, "nguyenvana")).toBeNull();
    }
  });

  it("độ dài tối thiểu 10", () => {
    expect(generatePassword("u", 4).length).toBeGreaterThanOrEqual(10);
  });
});
