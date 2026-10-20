document.addEventListener( 'DOMContentLoaded', function( ) {
    const button = document.querySelector( '#example-button' );
    const panel = document.getElementById( 'example-panel' );

    button.addEventListener( 'click', function( ) {
        const label = button.dataset.label;
        // ruleid: lutece-js-dom-xss
        panel.innerHTML = '<strong>' + label + '</strong>';
        // ruleid: lutece-js-dom-xss
        panel.insertAdjacentHTML( 'beforeend', button.getAttribute( 'data-title' ) );
        // ok: lutece-js-dom-xss
        panel.textContent = label;
        // ok: lutece-js-dom-xss
        panel.innerHTML = '<span class="spinner-border"></span>';
        // ok: lutece-js-dom-xss
        panel.setAttribute( 'aria-label', label );
        // ok: lutece-js-dom-xss
        panel.innerHTML = DOMPurify.sanitize( label );
    } );

    const params = new URLSearchParams( window.location.search );
    const message = params.get( 'message' );
    if ( message ) {
        // ruleid: lutece-js-dom-xss
        document.getElementById( 'message' ).innerHTML = message;
    }
    // ruleid: lutece-js-dom-xss
    document.write( location.hash.substring( 1 ) );
    // ruleid: lutece-js-dom-xss
    window.location.href = button.dataset.url;
    // ok: lutece-js-dom-xss
    window.location.href = 'jsp/site/Portal.jsp?page=example&id=' + encodeURIComponent( button.dataset.id );
} );

$( function( ) {
    $( '.example-item' ).on( 'click', function( ) {
        const title = $( this ).data( 'title' );
        // ruleid: lutece-js-dom-xss
        $( '#example-title' ).html( title );
        // ruleid: lutece-js-dom-xss
        $( '#example-list' ).append( '<li>' + $( this ).attr( 'data-name' ) + '</li>' );
        // ok: lutece-js-dom-xss
        $( '#example-title' ).text( title );
        // ok: lutece-js-dom-xss
        $( '#example-list' ).append( $( '<li>' ).text( title ) );
        // ok: lutece-js-dom-xss
        $( '#example-count' ).html( parseInt( $( this ).data( 'count' ), 10 ) );
    } );
} );

function setCounter( field ) {
    const max = field.getAttribute( 'maxlength' );
    if ( !isNaN( max ) && max > 0 ) {
        // ok: lutece-js-dom-xss
        field.parentElement.insertAdjacentHTML( 'beforeend', `<small>${max} max</small>` );
    }
    // ruleid: lutece-js-dom-xss
    field.parentElement.insertAdjacentHTML( 'beforeend', `<small>${max} max</small>` );
}

function showPreview( element ) {
    const html = element.getAttribute( 'data-preview' );
    // ruleid: lutece-js-dom-xss
    element.outerHTML = html;
}
