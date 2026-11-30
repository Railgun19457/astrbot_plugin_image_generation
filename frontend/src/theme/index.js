import { createVuetify } from "vuetify";
import { aliases as baseAliases, mdi } from "vuetify/iconsets/mdi-svg";
import {
  mdiAccountGroupOutline,
  mdiCheckCircleOutline,
  mdiClose,
  mdiDownload,
  mdiFormatListBulleted,
  mdiImageMultipleOutline,
  mdiImageOutline,
  mdiMagnify,
  mdiOpenInNew,
  mdiPlus,
  mdiRefresh,
  mdiSend,
  mdiStopCircleOutline,
  mdiViewDashboardOutline,
} from "@mdi/js";

// Synced with AstrBot 4.30 dashboard/src/theme/LightTheme.ts.
const PurpleTheme = {
  dark: false,
  variables: {
    "border-color": "#1e88e5",
    "carousel-control-size": 10,
  },
  colors: {
    primary: "#3c96ca",
    secondary: "#2f86bd",
    info: "#03c9d7",
    success: "#00c853",
    accent: "#FFAB91",
    warning: "#ffc107",
    error: "#f44336",
    lightprimary: "#eef2f6",
    lightsecondary: "#e8f3fa",
    lightsuccess: "#b9f6ca",
    lighterror: "#f9d8d8",
    lightwarning: "#fff8e1",
    primaryText: "#1b1c1d",
    secondaryText: "#000000aa",
    darkprimary: "#1565c0",
    darksecondary: "#236b99",
    borderLight: "#d0d0d0",
    border: "#d0d0d0",
    inputBorder: "#787878",
    containerBg: "#fffffff4",
    surface: "#fff",
    "on-surface-variant": "#fff",
    gray100: "#fafafacc",
    primary200: "#90caf9",
    secondary200: "#8cc4e1",
    background: "#f8f9fb",
    overlay: "#ffffffaa",
    codeBg: "#ececec",
    preBg: "rgb(249, 249, 249)",
    code: "rgb(13, 13, 13)",
    chatMessageBubble: "#e7ebf4",
    mcpCardBg: "#ecf2faff",
  },
};

// Synced with AstrBot 4.30 dashboard/src/theme/DarkTheme.ts.
const PurpleThemeDark = {
  dark: true,
  variables: {
    "border-color": "#3c96ca",
    "carousel-control-size": 10,
  },
  colors: {
    primary: "#5ba4d4",
    secondary: "#4a95c4",
    info: "#03c9d7",
    success: "#52c41a",
    accent: "#FFAB91",
    warning: "#faad14",
    error: "#ff4d4f",
    lightprimary: "#1a2e3d",
    lightsecondary: "#1a2e3d",
    lightsuccess: "#1a3a1a",
    lighterror: "#3d1a1a",
    lightwarning: "#3d351a",
    primaryText: "#e8eaed",
    secondaryText: "#ffffffdd",
    darkprimary: "#3a8ab8",
    darksecondary: "#3a8ab8",
    borderLight: "#3a3a3a",
    border: "#333333ee",
    inputBorder: "#787878",
    containerBg: "#1a1a1a",
    surface: "#242424",
    "on-surface-variant": "#e0e0e0",
    gray100: "#cccccccc",
    primary200: "#84c9ea",
    secondary200: "#8cc4e1",
    background: "#1a1a1a",
    overlay: "#111111aa",
    codeBg: "#282833",
    preBg: "rgb(23, 23, 23)",
    code: "#ffffffdd",
    chatMessageBubble: "#2d2e30",
    mcpCardBg: "#2a2a2a",
  },
};

export const aliases = {
  ...baseAliases,
  refresh: mdiRefresh,
  download: mdiDownload,
  close: mdiClose,
  plus: mdiPlus,
  send: mdiSend,
  stop: mdiStopCircleOutline,
  openInNew: mdiOpenInNew,
  image: mdiImageOutline,
  images: mdiImageMultipleOutline,
  dashboard: mdiViewDashboardOutline,
  list: mdiFormatListBulleted,
  success: mdiCheckCircleOutline,
  users: mdiAccountGroupOutline,
  search: mdiMagnify,
};

export const vuetify = createVuetify({
  theme: {
    defaultTheme: "PurpleTheme",
    themes: { PurpleTheme, PurpleThemeDark },
  },
  icons: {
    defaultSet: "mdi",
    aliases,
    sets: { mdi },
  },
  defaults: {
    VCard: { rounded: "lg" },
    VTextField: { rounded: "lg" },
    VTextarea: { rounded: "lg" },
    VFileInput: { rounded: "lg" },
    VSelect: {
      rounded: "lg",
      menuProps: { offset: 6, maxHeight: 320 },
    },
    VAutocomplete: {
      rounded: "lg",
      menuProps: { offset: 6, maxHeight: 320 },
    },
    VSnackbar: { elevation: 6, rounded: "lg" },
    VTooltip: { location: "top" },
  },
});

export const THEME_LIGHT = "PurpleTheme";
export const THEME_DARK = "PurpleThemeDark";
