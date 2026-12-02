import { sessionFromSearch } from "./links.js";
import { api } from "./services.js";

// "Go to VR": the final picture of the session, full screen. The session comes from the URL.
const image = document.getElementById("final");
const message = document.getElementById("message");

function fail(text) {
  image.hidden = true;
  message.hidden = false;
  message.textContent = text;
}

const sessionId = sessionFromSearch(window.location.search);
if (!sessionId) {
  fail("No session given: open this page with the Go to VR button.");
} else {
  image.onload = () => {
    message.hidden = true;
    image.hidden = false;
  };
  image.onerror = () => fail("The final picture is not available yet: validate the design first.");
  api
    .fetchImage(api.conceptImageUrl(sessionId, "final"))
    .then((objectUrl) => {
      image.src = objectUrl;
    })
    .catch((error) =>
      fail(
        error.status === 401
          ? "The API key is missing or wrong: check VITE_API_KEY."
          : "The final picture is not available yet: validate the design first.",
      ),
    );
}
