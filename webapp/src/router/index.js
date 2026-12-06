// This file was edited with the assistance of an AI model and requires human review from the contributor.
import { createRouter, createWebHistory } from "vue-router";
import Samples from "../views/Samples.vue";
import Equipment from "../views/Equipment.vue";
import StartingMaterials from "../views/StartingMaterials.vue";
import Collections from "@/views/Collections.vue";
import Tags from "@/views/Tags.vue";
import NotFound from "../views/NotFound.vue";
import EditPage from "../views/EditPage.vue";
import CollectionPage from "../views/CollectionPage.vue";
import ItemGraphPage from "@/views/ItemGraphPage.vue";
import Admin from "@/views/Admin.vue";
import Login from "../views/Login.vue";
import { API_URL, HIDE_COLLECTIONS, WEBSITE_TITLE } from "@/resources.js";
import { getInfo } from "@/server_fetch_utils.js";
import store from "@/store/index.js";

const routes = [
  {
    path: "/about",
    name: "About",
    // route level code-splitting: this generates a separate chunk for this route,
    // which is lazy-loaded when the route is visited.
    component: () => import("../views/About.vue"),
  },
  {
    path: "/samples",
    name: "samples",
    alias: "/",
    component: Samples,
  },
  {
    path: "/login",
    name: "login",
    alias: "/next/login",
    component: Login,
  },
  {
    // Emailed sign-in links point here, with the token in the URL fragment
    path: "/login/confirm",
    name: "login confirm",
    component: () => import("../views/EmailSignIn.vue"),
    props: { mode: "signin" },
  },
  {
    // Emailed contact email verification links point here, with the token in the URL fragment
    path: "/verify-email",
    name: "verify email",
    component: () => import("../views/EmailSignIn.vue"),
    props: { mode: "verify" },
  },
  {
    path: "/equipment",
    name: "equipment",
    alias: "/",
    component: Equipment,
  },
  {
    path: "/edit/:id",
    name: "edit",
    component: EditPage,
  },
  {
    path: "/items/:refcode",
    name: "edit item",
    component: EditPage,
  },
  {
    path: "/starting-materials",
    name: "starting-materials",
    component: StartingMaterials,
  },
  {
    path: "/collections",
    name: "collections",
    component: Collections,
  },
  {
    path: "/tags",
    name: "tags",
    component: Tags,
    // Only reachable when the backend reports the tags feature as enabled.
    beforeEnter: async (to, from, next) => {
      const serverInfo = store.state.serverInfo ?? (await getInfo());
      if (serverInfo.features?.tags) {
        next();
      } else {
        next({ path: "/" });
      }
    },
  },
  {
    path: "/collections/:id",
    name: "Collection",
    component: CollectionPage,
  },
  {
    path: "/item-graph/",
    name: "item-graph",
    component: ItemGraphPage,
  },
  {
    path: "/files/:pathMatch(.*)",
    name: "files-redirect",
    beforeEnter: (to) => {
      window.location.href = API_URL + "/files/" + to.params.pathMatch;
      return false;
    },
    component: NotFound,
  },
  { path: "/404", name: "notfound", component: NotFound },
  { path: "/:pathMatch(.*)*", component: NotFound },
  {
    path: "/admin",
    name: "admin",
    alias: "/",
    component: Admin,
  },
].filter((route) => !HIDE_COLLECTIONS || !["collections", "Collection"].includes(route.name));

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
});

router.beforeEach(async (to, from, next) => {
  // Links emailed by older versions passed the token in the query string of any page; send
  // them to the confirmation page, which will report that they are no longer valid
  if (to.query.token && !["login confirm", "verify email"].includes(to.name)) {
    next({ name: "login confirm", query: { token: to.query.token } });
    return;
  }

  const { getUserInfo } = await import("@/server_fetch_utils.js");
  const user = await getUserInfo();

  // Let unauthenticated users through to item pages with an access token (`at`)
  // so that sharing links work; the API will reject the request if the token is invalid.
  const hasItemAccessToken = to.name === "edit item" && Boolean(to.query.at);

  // Emailed links are opened while signed out (sign-in) or in (verification)
  const isPublicRoute = ["login", "login confirm", "verify email"].includes(to.name);

  if (!user && !isPublicRoute && !hasItemAccessToken) {
    next({ name: "login", query: { next: to.fullPath } });
    return;
  }

  const capitalizeFirstLetter = (string) => {
    return string ? string.charAt(0).toUpperCase() + string.slice(1) : "";
  };

  const nameMapping = {
    "starting-materials": "Inventory",
    "item-graph": "Graph View",
    "login confirm": "Sign in",
    "verify email": "Verify email",
  };

  let formattedName = nameMapping[to.name] || capitalizeFirstLetter(to.name);

  document.title = to.name
    ? to.params.id
      ? `${WEBSITE_TITLE} - ${formattedName}: ${to.params.id}`
      : `${WEBSITE_TITLE} - ${formattedName}`
    : WEBSITE_TITLE;

  next();
});

export default router;
