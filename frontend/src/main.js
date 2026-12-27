import FormField from "./components/common/FormField.vue";
import { createApp } from "vue";
import "vuetify/styles";
import App from "./App.vue";
import { vuetify } from "./theme";

createApp(App).component("FormField",FormField).use(vuetify).mount("#app");
