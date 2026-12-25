import { createSlice } from "@reduxjs/toolkit";

const adminSlice = createSlice({
  name: "admin",
  initialState: {
    users: [],
    maxPwdAgeDays: 0,
    logs: [],
    logsTotal: 0,
    settings: {},
    stats: null,
  },
  reducers: {
    setUsers(state, action) {
      state.users = action.payload.users;
      state.maxPwdAgeDays = action.payload.max_pwd_age_days;
    },
    setLogs(state, action) {
      state.logs = action.payload.logs;
      state.logsTotal = action.payload.total;
    },
    setSettings(state, action) {
      state.settings = action.payload;
    },
    setStats(state, action) {
      state.stats = action.payload;
    },
  },
});

export const { setUsers, setLogs, setSettings, setStats } = adminSlice.actions;
export default adminSlice.reducer;
