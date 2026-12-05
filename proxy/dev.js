/* Runs the server on this computer to try it before publishing:
   node --env-file=proxy/.env proxy/dev.js */
import {createServer} from "node:http";
import plan from "./api/plan.js";
import ask from "./api/ask.js";

const ROUTES = {"/api/plan":plan, "/api/ask":ask};

createServer((request, response) => {
  const handler = ROUTES[request.url];
  if (!handler){ response.statusCode = 404; return response.end(); }
  let raw = "";
  request.on("data", chunk => { raw += chunk; if (raw.length > 5000) request.destroy(); });
  request.on("end", () => { request.body = raw; handler(request, response); });
}).listen(8787, "127.0.0.1", () => console.log("http://127.0.0.1:8787/api/plan and /api/ask"));
