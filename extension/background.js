// Opens the side panel when the toolbar button is pressed. Page access comes only from activeTab, which the browser
// grants for the current tab on that user action: the extension does nothing on a page the user has not activated.
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
