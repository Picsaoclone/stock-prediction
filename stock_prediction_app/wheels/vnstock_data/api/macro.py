_D=False
_C='month'
_B='2025-04'
_A='2015-01'
from vnstock_data.base import BaseAdapter,dynamic_method
class Macro(BaseAdapter):
	'\n    Adapter for macroeconomic data from multiple providers (e.g. MBK).\n    \n    Usage:\n        from vnstock_data.api.macro import Macro\n        m = Macro(source="mbk", random_agent=False, show_log=False)\n        df = m.gdp(start="2015-01", end="2025-04", period="quarter")\n    ';_module_name='macro'
	def __init__(B,source='mbk',random_agent=_D,show_log=_D):
		A=source
		if A!='mbk':raise ValueError('Lớp Macro không hỗ trợ thay đổi tham số source.')
		super().__init__(source=A,random_agent=random_agent,show_log=show_log)
	@dynamic_method
	def gdp(self,start=_A,end=_B,period='quarter',keep_label=_D):'\n        Fetch GDP series.\n        '
	@dynamic_method
	def cpi(self,start=_A,end=_B,period=_C):'\n        Fetch CPI series.\n        '
	@dynamic_method
	def industry_prod(self,start=_A,end=_B,period=_C):'\n        Fetch Industrial Production series.\n        '
	@dynamic_method
	def import_export(self,start=_A,end=_B,period=_C):'\n        Fetch Import-Export series.\n        '
	@dynamic_method
	def retail(self,start=_A,end=_B,period=_C):'\n        Fetch Retail sales series.\n        '
	@dynamic_method
	def fdi(self,start=_A,end=_B,period=_C):'\n        Fetch Foreign Direct Investment series.\n        '
	@dynamic_method
	def money_supply(self,start=_A,end=_B,period=_C):'\n        Fetch Money Supply series.\n        '
	@dynamic_method
	def exchange_rate(self,start='2025-01-02',end='2025-04-10',period='day'):'\n        Fetch Exchange Rate series.\n        '
	@dynamic_method
	def population_labor(self,start=_A,end=_B,period='year'):'\n        Fetch Population and Labor series.\n        '