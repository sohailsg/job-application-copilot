// Local test portal: shows a message on submit and sends nothing anywhere.
document.getElementById("f").addEventListener("submit", (e) => { e.preventDefault(); document.getElementById("done").hidden = false; });
