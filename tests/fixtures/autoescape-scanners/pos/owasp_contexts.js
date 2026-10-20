document.addEventListener( 'click', function( event ) {
  event.target.innerHTML = event.target.dataset.label;
} );
