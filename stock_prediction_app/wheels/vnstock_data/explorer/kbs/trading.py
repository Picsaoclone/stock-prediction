'Trading module for KB Securities (KBS) data source.'
_Y='symbols'
_X='same-origin'
_W='application/json'
_V='keep-alive'
_U='en-US,en;q=0.9,vi;q=0.8'
_T='x-lang'
_S='Sec-Fetch-Site'
_R='Sec-Fetch-Mode'
_Q='Sec-Fetch-Dest'
_P='Content-Type'
_O='Connection'
_N='Accept-Language'
_M='stock'
_L='GET'
_K='symbol'
_J='coerce'
_I='page'
_H='source'
_G='exchange'
_F='HOSE'
_E='data'
_D='KBS.ext'
_C=None
_B=False
_A='timestamp'
import pandas as pd,json,re
from datetime import datetime
from typing import Optional,List
from vnai import agg_execution
from vnstock.core.utils.logger import get_logger
from vnstock.core.utils.parser import get_asset_type,camel_to_snake
from vnstock.core.utils.client import send_request,ProxyConfig
from vnstock_data.core.utils.user_agent import get_headers
from vnstock_data.explorer.kbs.const import _IIS_BASE_URL,_STOCK_TRADE_HISTORY_URL,_PUT_THROUGH_HISTORY_URL,_STOCK_MATCHED_BY_PRICE_URL,_STOCK_ISS_URL,_ODD_LOT_ISS_URL,_PUT_THROUGH_ISS_URL,_PRICE_BOARD_MAP,_ODD_LOT_MAP,_TRADE_HISTORY_MAP,_PUT_THROUGH_MAP,_MATCHED_BY_PRICE_MAP,_PRICE_BOARD_STANDARD_COLUMNS,_PUT_THROUGH_STANDARD_COLUMNS,_KBS_TO_SCHEMA_MAP,_EXCLUDED_COLUMNS,_EXCHANGE_CODE_MAP
logger=get_logger(__name__)
class Trading:
	'\n    Lớp truy cập dữ liệu giao dịch từ KB Securities (KBS).\n    '
	def __init__(A,symbol=_C,random_agent=_B,proxy_config=_C,show_log=_B,proxy_mode=_C,proxy_list=_C):
		"\n        Khởi tạo Trading client cho KBS.\n\n        Args:\n            symbol: Mã chứng khoán (VD: 'ACB', 'VNM'). Optional cho market-wide queries.\n            random_agent: Sử dụng user agent ngẫu nhiên. Mặc định False.\n            proxy_config: Cấu hình proxy. Mặc định None.\n            show_log: Hiển thị log debug. Mặc định False.\n            proxy_mode: Chế độ proxy (try, rotate, random, single). Mặc định None.\n            proxy_list: Danh sách proxy URLs. Mặc định None.\n        ";F=proxy_mode;E=show_log;D=proxy_config;C=symbol;B=proxy_list;A.symbol=C.upper()if C else _C;A.data_source='KBS';A.base_url=_IIS_BASE_URL;A.headers=get_headers(data_source=A.data_source,random_agent=random_agent);A.show_log=E
		if D is _C:
			H=F if F else'try';G='direct'
			if B and len(B)>0:G='proxy'
			A.proxy_config=ProxyConfig(proxy_mode=H,proxy_list=B,request_mode=G)
		else:A.proxy_config=D
		if A.symbol:A.asset_type=get_asset_type(A.symbol)
		if not E:logger.setLevel('CRITICAL')
	@agg_execution(_D)
	def price_history(self,*A,**B):return self.trade_history(*A,**B)
	@agg_execution(_D)
	def trade_history(self,page=1,page_size=100,show_log=_B):
		"\n        Truy xuất lịch sử giao dịch của mã chứng khoán.\n\n        Args:\n            page: Số trang. Mặc định 1.\n            page_size: Số lượng bản ghi mỗi trang. Mặc định 100.\n            show_log: Hiển thị log debug.\n\n        Returns:\n            DataFrame chứa lịch sử giao dịch với các cột chuẩn hóa.\n\n        Examples:\n            >>> trading = Trading('ACB')\n            >>> df = trading.trade_history(page=1, page_size=100)\n\n        Raises:\n            ValueError: Nếu không có symbol được chỉ định.\n        ";E=show_log;D=page_size;A=self
		if not A.symbol:raise ValueError('Symbol is required for trade_history method.')
		F=f"{_STOCK_TRADE_HISTORY_URL}/{A.symbol}";G={_I:page,'pageSize':D};C=send_request(url=F,headers=A.headers,method=_L,params=G,show_log=E or A.show_log,proxy_list=A.proxy_config.proxy_list,proxy_mode=A.proxy_config.proxy_mode,request_mode=A.proxy_config.request_mode,auto_fetch=A.proxy_config.auto_fetch,validate_proxies=A.proxy_config.validate_proxies,prefer_speed=A.proxy_config.prefer_speed)
		if not C:return pd.DataFrame()
		if isinstance(C,dict)and _E in C:C=C[_E]
		if not C or not isinstance(C,list):return pd.DataFrame()
		B=pd.DataFrame(C);B=B.rename(columns=_TRADE_HISTORY_MAP)
		if _A in B.columns:B[_A]=pd.to_datetime(B[_A],unit='ms',errors=_J)
		B.attrs[_K]=A.symbol;B.attrs[_H]=A.data_source;B.attrs[_I]=page;B.attrs['page_size']=D
		if E or A.show_log:logger.info(f"Truy xuất thành công {len(B)} bản ghi lịch sử giao dịch cho {A.symbol}.")
		return B
	@agg_execution(_D)
	def matched_by_price(self,show_log=_B):
		"\n        Truy xuất dữ liệu khớp lệnh theo từng mức giá.\n\n        Args:\n            show_log: Hiển thị log debug.\n\n        Returns:\n            DataFrame chứa dữ liệu khớp lệnh theo giá với các cột chuẩn hóa.\n\n        Examples:\n            >>> trading = Trading('ACB')\n            >>> df = trading.matched_by_price()\n\n        Raises:\n            ValueError: Nếu không có symbol được chỉ định.\n        ";C=show_log;A=self
		if not A.symbol:raise ValueError('Symbol is required for matched_by_price method.')
		E=f"{_STOCK_MATCHED_BY_PRICE_URL}/{A.symbol}";D=send_request(url=E,headers=A.headers,method=_L,show_log=C or A.show_log,proxy_list=A.proxy_config.proxy_list,proxy_mode=A.proxy_config.proxy_mode,request_mode=A.proxy_config.request_mode)
		if not D:return pd.DataFrame()
		B=pd.DataFrame(D);B=B.rename(columns=_MATCHED_BY_PRICE_MAP);B.attrs[_K]=A.symbol;B.attrs[_H]=A.data_source
		if C or A.show_log:logger.info(f"Truy xuất thành công dữ liệu khớp lệnh theo giá cho {A.symbol}.")
		return B
	def _fetch_stock_board(C,symbols_list,show_log=_B):
		'\n        Fetch stock board (lô chẵn) data from /stock/iss endpoint.\n        \n        Args:\n            symbols_list: List of stock symbols.\n            show_log: Show debug logs.\n            \n        Returns:\n            DataFrame with stock board data.\n        ';import requests as F;G=_STOCK_ISS_URL;H={'code':','.join(symbols_list)}
		try:
			D=C.headers.copy();D.update({_N:_U,_O:_V,_P:_W,'DNT':'1',_Q:'empty',_R:'cors',_S:_X,_T:'vi'});E=F.post(G,headers=D,data=json.dumps(H),timeout=30)
			if E.status_code in[200,201]:B=E.json()
			else:return pd.DataFrame()
		except Exception as I:
			if show_log or C.show_log:logger.error(f"Failed to fetch stock board data: {str(I)}")
			return pd.DataFrame()
		if not B or not isinstance(B,list):return pd.DataFrame()
		A=pd.DataFrame(B);A=A.rename(columns=_PRICE_BOARD_MAP)
		if _A in A.columns:A[_A]=pd.to_datetime(A[_A],unit='ms',errors=_J)
		return A
	def _fetch_put_through_board(B,symbols_list,show_log=_B):
		"\n        Fetch put-through board (thỏa thuận) data.\n        \n        Note: The put-through ISS endpoint doesn't exist. Use put_through() method instead\n        which fetches from /put-through/trade/history endpoint and returns all put-through data.\n        \n        Args:\n            symbols_list: List of stock symbols.\n            show_log: Show debug logs.\n            \n        Returns:\n            DataFrame with put-through board data filtered by symbols.\n        ";A=B.put_through(exchange=_F,page=1,show_log=show_log);A=A.loc[:,~A.columns.duplicated(keep='first')]
		if _K in A.columns and len(A)>0:A=A[A[_K].isin(symbols_list)].reset_index(drop=True)
		return A
	@agg_execution(_D)
	def price_board(self,symbols_list,board=_M,exchange=_F,show_log=_B,get_all=_B):
		"\n        Truy xuất bảng giá realtime cho danh sách mã chứng khoán.\n\n        Unified interface để lấy dữ liệu giá từ ba loại bảng giá:\n        - stock: Lô chẵn (giao dịch thông thường)\n        - odd_lot: Lô lẻ (giao dịch lô lẻ)\n        - put_through: Thỏa thuận (giao dịch thỏa thuận)\n\n        Args:\n            symbols_list: Danh sách mã chứng khoán (VD: ['ACB', 'VNM', 'HPG']).\n            board: Loại bảng giá ('stock', 'odd_lot', 'put_through'). Mặc định 'stock'.\n            exchange: Sàn giao dịch ('HOSE', 'HNX', 'UPCOM'). Mặc định 'HOSE'.\n            show_log: Hiển thị log debug.\n            get_all: Nếu True, trả về tất cả các cột. Nếu False (mặc định), chỉ trả về các cột tiêu chuẩn.\n\n        Returns:\n            DataFrame chứa thông tin giá realtime với các cột chuẩn hóa.\n            Mặc định chỉ trả về các cột tiêu chuẩn cho frontend.\n            Sử dụng get_all=True để lấy tất cả các cột có sẵn.\n\n        Examples:\n            >>> trading = Trading()\n            >>> df = trading.price_board(['ACB', 'VNM', 'HPG'])  # Stock board (standard columns)\n            >>> df = trading.price_board(['ACB', 'VNM', 'HPG'], get_all=True)  # All columns\n            >>> df = trading.price_board(['AAA', 'AAM'], board='odd_lot')  # Odd-lot board\n            >>> df = trading.price_board(['SCR'], board='put_through')  # Put-through board\n\n        Raises:\n            ValueError: Nếu symbols_list trống hoặc board không hợp lệ.\n        ";J='odd_lot';H=get_all;E=show_log;D=board;C=self;B=symbols_list
		if not B:raise ValueError('symbols_list không được để trống.')
		I=[_M,J,'put_through']
		if D not in I:raise ValueError(f"board không hợp lệ. Các giá trị hợp lệ: {I}")
		B=[A.upper()for A in B]
		if D==_M:A=C._fetch_stock_board(B,E);F='lô chẵn';G=_PRICE_BOARD_STANDARD_COLUMNS
		elif D==J:A=C.odd_lot(symbols_list=B,exchange=exchange,show_log=E);F='lô lẻ';G=_PRICE_BOARD_STANDARD_COLUMNS
		else:A=C._fetch_put_through_board(B,E);F='thỏa thuận';G=_PUT_THROUGH_STANDARD_COLUMNS
		if len(A)>0:
			if not H:K=[B for B in G if B in A.columns];A=A[K]
			else:L=[A for A in A.columns if A not in _EXCLUDED_COLUMNS];A=A[L]
			if _G in A.columns:A[_G]=A[_G].map(lambda x:_EXCHANGE_CODE_MAP.get(x,x)if pd.notna(x)else x)
		A.attrs[_Y]=B;A.attrs['board']=D;A.attrs[_H]=C.data_source;A.attrs['get_all']=H
		if E or C.show_log:logger.info(f"Truy xuất thành công bảng giá {F} cho {len(B)} mã chứng khoán.")
		return A
	@agg_execution(_D)
	def odd_lot(self,symbols_list=_C,exchange=_F,show_log=_B):
		"\n        Truy xuất dữ liệu giao dịch lô lẻ (odd-lot) cho danh sách mã chứng khoán.\n\n        Note: Phương thức này là alias cho price_board() với data_type='odd_lot'.\n        Khuyến nghị sử dụng price_board(symbols_list, data_type='odd_lot') thay vì phương thức này.\n\n        Args:\n            symbols_list: Danh sách mã chứng khoán. Nếu None, truy xuất toàn bộ sàn.\n            exchange: Sàn giao dịch ('HOSE', 'HNX', 'UPCOM'). Mặc định 'HOSE'.\n            show_log: Hiển thị log debug.\n\n        Returns:\n            DataFrame chứa dữ liệu giao dịch lô lẻ với các cột chuẩn hóa.\n\n        Examples:\n            >>> trading = Trading()\n            >>> df = trading.odd_lot(symbols_list=['AAA', 'AAM'])\n            >>> df_all = trading.odd_lot(exchange='HOSE')\n\n        Raises:\n            ValueError: Nếu exchange không hợp lệ.\n        ";F=show_log;E=exchange;D=self;B=symbols_list;G=[_F,'HNX','UPCOM']
		if E not in G:raise ValueError(f"Exchange không hợp lệ. Các giá trị hợp lệ: {G}")
		K=f"{_IIS_BASE_URL}/odd-lot/iss"
		if B:B=[A.upper()for A in B];H={'code':','.join(B)}
		else:H={_G:E}
		import requests as L
		try:
			I=D.headers.copy();I.update({_N:_U,_O:_V,_P:_W,'DNT':'1',_Q:'empty',_R:'cors',_S:_X,_T:'vi'});J=L.post(K,headers=I,data=json.dumps(H),timeout=30)
			if J.status_code in[200,201]:C=J.json()
			else:return pd.DataFrame()
		except Exception as M:
			if F or D.show_log:logger.error(f"Failed to fetch odd_lot data: {str(M)}")
			return pd.DataFrame()
		if not C:return pd.DataFrame()
		if isinstance(C,dict)and _E in C:C=C[_E]
		if not C or not isinstance(C,list):return pd.DataFrame()
		A=pd.DataFrame(C);A=A.rename(columns=_ODD_LOT_MAP)
		if _A in A.columns:A[_A]=pd.to_datetime(A[_A],errors=_J)
		if B:A.attrs[_Y]=B
		A.attrs[_G]=E;A.attrs[_H]=D.data_source
		if F or D.show_log:
			if B:logger.info(f"Truy xuất thành công {len(A)} bản ghi giao dịch lô lẻ cho {len(B)} mã chứng khoán.")
			else:logger.info(f"Truy xuất thành công {len(A)} bản ghi giao dịch lô lẻ cho sàn {E}.")
		return A
	@agg_execution(_D)
	def put_through(self,exchange=_F,page=1,show_log=_B):
		"\n        Truy xuất dữ liệu giao dịch thỏa thuận (put-through) theo sàn.\n\n        Args:\n            exchange: Sàn giao dịch ('HOSE', 'HNX', 'UPCOM'). Mặc định 'HOSE'.\n            page: Số trang. Mặc định 1.\n            show_log: Hiển thị log debug.\n\n        Returns:\n            DataFrame chứa dữ liệu giao dịch thỏa thuận với các cột chuẩn hóa.\n\n        Examples:\n            >>> trading = Trading()\n            >>> df = trading.put_through(exchange='HOSE', page=1)\n\n        Raises:\n            ValueError: Nếu exchange không hợp lệ.\n        ";E=show_log;D=exchange;C=self;F=[_F,'HNX','UPCOM']
		if D not in F:raise ValueError(f"Exchange không hợp lệ. Các giá trị hợp lệ: {F}")
		G=f"{_PUT_THROUGH_HISTORY_URL}/{D}";H={_I:page};B=send_request(url=G,headers=C.headers,method=_L,params=H,show_log=E or C.show_log,proxy_list=C.proxy_config.proxy_list,proxy_mode=C.proxy_config.proxy_mode,request_mode=C.proxy_config.request_mode)
		if not B:return pd.DataFrame()
		if isinstance(B,dict)and _E in B:B=B[_E]
		if not B or not isinstance(B,list):return pd.DataFrame()
		A=pd.DataFrame(B);A=A.rename(columns=_PUT_THROUGH_MAP)
		if _A in A.columns:A[_A]=pd.to_datetime(A[_A],errors=_J)
		A.attrs[_G]=D;A.attrs[_H]=C.data_source;A.attrs[_I]=page
		if E or C.show_log:logger.info(f"Truy xuất thành công {len(A)} bản ghi giao dịch thỏa thuận cho sàn {D}.")
		return A
from vnstock_data.core.registry import ProviderRegistry
ProviderRegistry.register('trading','kbs',Trading)