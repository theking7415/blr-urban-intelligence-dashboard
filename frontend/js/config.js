// Shared frontend config. Loaded first on every page, before any other script,
// so page scripts and shared components (search, colours) all agree on one
// API_BASE rather than each declaring its own (which would collide at load).
//
// Hardcoded for local dev; revisit before deploy — see CLAUDE.md § Notes.
const API_BASE = "http://127.0.0.1:8000";
