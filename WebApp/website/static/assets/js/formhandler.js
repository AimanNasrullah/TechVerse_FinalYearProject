// Loaded on every page by base.html, but only the details/updateDetails forms have #qualiDropdown.
var qualiDropdown = document.getElementById('qualiDropdown');
if (qualiDropdown) {
  qualiDropdown.addEventListener('change', function() {
    var otherInput = document.getElementById('other-quali');
    if (this.value === 'other') {
        otherInput.style.display = 'block'; // Show the input field
        // Only clear the input if it was previously hidden
        if (otherInput.style.display === 'none') {
            otherInput.value = ''; // Clear previous value
        }
    } else {
        otherInput.style.display = 'none'; // Hide the input field
        // Do not clear the value here to retain the value unless it's really necessary
    }
  });
}

// Handling Events
// Events are actions that occur as a result of the user's interaction or other browser activities. JavaScript can respond to these events (like clicks, input changes, etc.).

// Commonly Used Events:
// click: Triggered by a mouse click.
// change: Occurs when the value of an input, select, or textarea element has been changed.
// load: Fired when a resource and its dependent resources have finished loading.
