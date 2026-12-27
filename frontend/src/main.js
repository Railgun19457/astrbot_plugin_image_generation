import { createApp } from "vue";
import "vuetify/styles";
import "./styles/shared.css";
import App from "./App.vue";
import FormField from "./components/common/FormField.vue";
import { vuetify } from "./theme";

createApp(App).component("FormField", FormField).use(vuetify).mount("#app");
