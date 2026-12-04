<#macro button name='' id='' type='button' style='' class='' value='' title='' tooltip='' tabIndex='' disabled=false params={} deprecated...>
<button<@commonAttrs id=id class=class params=params /> type="${type}"><#nested></button>
</#macro>
<#macro aButton href='' target='' class='' title='' params={}>
<a href="${href}"><#nested></a>
</#macro>
<#macro tform action='' enctype='' params={}>
<form action="${action}"><#nested></form>
</#macro>
<#macro input name='' required=false min=0 params={}>
<input name="${name}">
</#macro>
<#macro div class='' params={}>
<div<@commonAttrs class=class params=params />><#nested></div>
</#macro>
<#macro span params={}>
<span><#nested></span>
</#macro>
<#macro box titleParams={} params={}>
<div><h2<@commonAttrs params=titleParams />></h2><#nested></div>
</#macro>
<#macro radioButton name='' class='' labelClass='' params={}>
<div class="form-check"${htmlAttributes(params)}><input class="form-check-input ${class}" type="radio" name="${name}"><label class="${labelClass}"></label></div>
</#macro>
<#macro checkBox name='' class='' params={}>
<input type="checkbox" class="form-check-input ${class}" name="${name}"${htmlAttributes(params)}>
</#macro>
<#macro panel class='' classExtra='' params={}>
<div<@commonAttrs classBase='panel' class=class classExtra=classExtra params=params />><#nested></div>
</#macro>
<#macro code id='' class='' deprecated...>
<pre><code><#nested></code></pre>
</#macro>
