<#macro button name='' id='' type='button' style='' class='' value='' title='' tabIndex='' disabled=false params={} deprecated...>
<button type="${type}"><#nested></button>
</#macro>
<#macro aButton href='' target='' class='' title='' params={}>
<a href="${href}"><#nested></a>
</#macro>
<#macro tform action='' enctype='' params={}>
<form action="${action}"><#nested></form>
</#macro>
<#macro input name='' required=false params={}>
<input name="${name}">
</#macro>
<#macro div class='' params={}>
<div class="${class}"><#nested></div>
</#macro>
<#macro span params={}>
<span><#nested></span>
</#macro>
