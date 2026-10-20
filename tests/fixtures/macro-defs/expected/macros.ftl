<#--
Macro: box
Parameters:
- titleParams (map, optional): attributes of the title.
- params (map, optional): additional HTML attributes as name/value pairs, e.g. {'aria-label': label}. Names out of the allow list of htmlAttributes (event handlers, URLs, styles...) are refused and every value is escaped. Default: {}.
-->
<#macro box title='' titleParams={} class='' params={} deprecated...>
<div<@commonAttrs class=class params=params />>
	<h2${htmlAttributes(titleParams)}>${title}</h2>
	<#nested>
</div>
</#macro>
<#macro field name additionalParameters={} params={}>
<input name="${name}"${htmlAttributes(additionalParameters)}<@commonAttrs params=params />>
</#macro>
<#macro link href labelParams={} params={}>
<a href="${href}"${htmlAttributes(params)}><span${htmlAttributes(labelParams)}>x</span></a>
</#macro>
<#macro badge label badgeParams='' params=''>
<#local all = params + ' role="status"' />
<span ${all?no_esc} data-x="${badgeParams}">${label}</span>
</#macro>
<#macro list attrs={}>
<ul<#if attrs?has_content> data-n="${attrs?size}"</#if>></ul>
</#macro>
<#macro done params={}>
<p<@commonAttrs params=params />></p>
</#macro>
<#macro other params={}>
<@box params=extraParams />
</#macro>
<#macro group label params={}>
<@box params=params + {'role': 'group'} />
<@box params={'role': 'note', 'aria-label': label} />
<@box attrs={'role': 'note'} + extra />
</#macro>
<#--
- params - map - optional - additional HTML attributes as name/value pairs, e.g. {'aria-label': label}; default {}
-->
<#macro wrapper params={}>
<div<@commonAttrs params=params />></div>
</#macro>
