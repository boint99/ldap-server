import { configureStore } from "@reduxjs/toolkit";
import authReducer from "./authSlice";
import adminReducer from "./adminSlice";

export const store = configureStore({
  reducer: {
    auth: authReducer,
    admin: adminReducer,
  },
  // Chỉ bật Redux DevTools ở DEV. Ở bản build production (import.meta.env.DEV = false)
  // sẽ TẮT hẳn → không để lộ toàn bộ store (danh sách user, log, stats) qua extension.
  devTools: import.meta.env.DEV,
});
