document.addEventListener( 'click', function( event ) {
  event.target.textContent = event.target.dataset.label;
} );
