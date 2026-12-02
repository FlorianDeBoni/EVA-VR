/** URLs of the pages of the app that are not the chat. */

/** The page that shows the final picture of a session full screen ("Go to VR"). */
export const vrPageUrl = (sessionId, base = import.meta.env?.BASE_URL ?? "/") =>
  `${base}vr.html?session=${encodeURIComponent(sessionId)}`;

/** The session id carried by the URL of the VR page, or null. */
export const sessionFromSearch = (search) => new URLSearchParams(search).get("session");

/** The page with the interactive documentation of the API (Swagger UI). */
export const docsPageUrl = (base = import.meta.env?.BASE_URL ?? "/") => `${base}docs.html`;

/** The OpenAPI document the backend publishes, from which the documentation page is built. */
export const openApiUrl = (apiUrl) => `${apiUrl.replace(/\/$/, "")}/openapi.json`;
