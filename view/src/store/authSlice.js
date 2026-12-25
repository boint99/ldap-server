import { createSlice } from "@reduxjs/toolkit";

const authSlice = createSlice({
  name: "auth",
  initialState: {
    isAuthenticated: false,
    user: null, // { username, display_name }
    checked: false, // đã gọi /api/admin/me chưa
  },
  reducers: {
    setAuth(state, action) {
      state.isAuthenticated = true;
      state.user = action.payload;
      state.checked = true;
    },
    clearAuth(state) {
      state.isAuthenticated = false;
      state.user = null;
      state.checked = true;
    },
    setChecked(state) {
      state.checked = true;
    },
  },
});

export const { setAuth, clearAuth, setChecked } = authSlice.actions;
export default authSlice.reducer;
