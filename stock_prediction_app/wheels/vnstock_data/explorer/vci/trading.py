_m='organ_code'
_l='time_frame'
_k='open_price'
_j='listingInfo'
_i='listing_exchange'
_h='coerce'
_g='content'
_f='foreign'
_e='toDate'
_d='fromDate'
_c='ONE_DAY'
_b='timeFrame'
_a='accumulated_value'
_Z='accumulated_volume'
_Y='lowest'
_X='highest'
_W='stock'
_V='matchPrice'
_U='bidAsk'
_T='size'
_S='page'
_R='1D'
_Q='source'
_P='ticker'
_O='session'
_N='symbols'
_M='volume'
_L='price'
_K='data'
_J='VCI'
_I='trading_date'
_H='symbol'
_G=True
_F='HOSE'
_E='VCI.ext'
_D='exchange'
_C='time'
_B=False
_A=None
from typing import List,Optional,Union,Dict,Any
import json,pandas as pd,requests
from vnai import agg_execution
from vnstock.core.utils.logger import get_logger
from vnstock.core.utils.parser import get_asset_type,camel_to_snake,flatten_data
from vnstock.core.utils.transform import flatten_hierarchical_index
from vnstock.explorer.vci.const import _TRADING_URL
from vnstock_data.core.utils.client import ProxyConfig,send_request
from vnstock_data.core.utils.user_agent import get_headers
from vnstock_data.core.utils.parser import filter_columns_by_language
from vnstock_data.core.utils.validation import validate_date
from vnstock_data.explorer.vci.const import _VCIQ_URL,_REPORT_RESOLUTION,_ODD_LOT_URL,_PUT_THROUGH_URL,_ODD_LOT_MAP,_PUT_THROUGH_MAP,_ODD_LOT_STANDARD_COLUMNS,_PUT_THROUGH_STANDARD_COLUMNS
logger=get_logger(__name__)
class Trading:
	'\n    Truy xuất dữ liệu giao dịch của mã chứng khoán từ nguồn dữ liệu VCI.\n    '
	def __init__(A,symbol,random_agent=_B,proxy_config=_A,show_log=_B):
		C=show_log;B=proxy_config;A.symbol=symbol.upper();A.asset_type=get_asset_type(A.symbol);A.base_url=_VCIQ_URL;A.headers=get_headers(data_source=_J,random_agent=random_agent);A.proxy_config=B if B is not _A else ProxyConfig()
		if not C:logger.setLevel('CRITICAL')
		A.show_log=C
	def _process_dates(C,start,end):
		'\n        Validate and process start/end dates for API requests.\n        \n        Args:\n            start (str, optional): Start date in YYYY-mm-dd format\n            end (str, optional): End date in YYYY-mm-dd format\n            \n        Returns:\n            tuple: Processed dates in YYYYMMDD format or (None, None) if invalid\n        ';B=end;A=start
		if A and B:
			if not validate_date(A)or not validate_date(B):logger.error('Invalid date format. Please use the format YYYY-mm-dd.');return _A,_A
			else:return A.replace('-',''),B.replace('-','')
		return _A,_A
	def _fetch_data(A,endpoint,params):
		"\n        Core function to fetch data from VCI API endpoints.\n        \n        Args:\n            endpoint (str): API endpoint path (e.g., 'price-history-summary')\n            params (dict): Query parameters for the API request\n            \n        Returns:\n            dict: Raw JSON response from VCI API\n            \n        Raises:\n            requests.exceptions.RequestException: For HTTP-related errors\n            ValueError: For JSON parsing errors\n        ";B=endpoint;C=f"{A.base_url}/v1/company/{A.symbol}/{B}"
		try:
			D=send_request(C,headers=A.headers,method='GET',params=params,show_log=A.show_log,proxy_list=A.proxy_config.proxy_list,proxy_mode=A.proxy_config.proxy_mode,request_mode=A.proxy_config.request_mode)
			if A.show_log:logger.info(f"Successfully fetched data from {B} for {A.symbol}")
			return D
		except Exception as E:logger.error(f"Error fetching data from {B} for {A.symbol}: {E}");raise
	def _to_dataframe(D,data,data_path=_A):
		"\n        Convert API response data to pandas DataFrame with flexible data path extraction.\n        \n        Args:\n            data (dict): Raw JSON response from API\n            data_path (list, optional): Path to extract data from nested structure \n                                       (e.g., ['data'] or ['data', 'content'])\n                                       If None, defaults to ['data']\n            \n        Returns:\n            pd.DataFrame: Processed DataFrame with snake_case columns\n        ";B=data_path
		try:
			if B is _A:B=[_K]
			A=data
			for E in B:
				if isinstance(A,dict)and E in A:A=A[E]
				else:logger.warning(f"Data path {B} not found in response for {D.symbol}");return pd.DataFrame()
			if not A:logger.warning(f"No data found at path {B} for {D.symbol}");return pd.DataFrame()
			if isinstance(A,list):C=pd.DataFrame(A)
			elif isinstance(A,dict):C=pd.DataFrame([A])
			else:logger.error(f"Unexpected data type at path {B}: {type(A)}");return pd.DataFrame()
			if not C.empty:C.columns=[camel_to_snake(A)for A in C.columns]
			return C
		except(KeyError,TypeError,Exception)as F:logger.error(f"Unexpected error processing data for {D.symbol}: {F}");raise
	def _process_bid_ask_data(F,item,row):
		'\n        Extract and process bid/ask prices and volumes from item data.\n        \n        Args:\n            item (dict): Raw item data from API response\n            row (dict): Row dictionary to populate with bid/ask data\n        ';B=row
		try:
			C=item.get(_U,{});G=C.get('bidPrices',[])
			for(A,D)in enumerate(G,start=1):B[f"bidAsk_bid_{A}_price"]=D.get(_L);B[f"bidAsk_bid_{A}_volume"]=D.get(_M)
			H=C.get('askPrices',[])
			for(A,E)in enumerate(H,start=1):B[f"bidAsk_ask_{A}_price"]=E.get(_L);B[f"bidAsk_ask_{A}_volume"]=E.get(_M)
		except(KeyError,TypeError,AttributeError)as I:logger.debug(f"Error processing bid/ask data for {F.symbol}: {I}")
	def _normalize_exchange_code(B,df,column_name):
		'\n        Normalize exchange codes (HSX → HOSE) for consistency.\n        \n        Args:\n            df (pd.DataFrame): DataFrame to normalize\n            column_name (str): Column name to normalize\n        ';A=column_name
		if A in df.columns:df[A]=df[A].map(lambda x:_F if x=='HSX'else x)
	def _flatten_price_board_columns(B,df,separator='_',drop_levels=_A):'\n        Flatten hierarchical columns in price board DataFrame.\n        \n        Args:\n            df (pd.DataFrame): DataFrame with MultiIndex columns\n            separator (str): Separator for flattened column names\n            drop_levels (int or list): Levels to drop during flattening\n            \n        Returns:\n            pd.DataFrame: DataFrame with flattened columns\n        ';A=flatten_hierarchical_index(df,separator=separator,drop_levels=drop_levels,handle_duplicates=_G);B._normalize_exchange_code(A,_i);return A
	def _fetch_stock_board(D,symbols_list,show_log=_B,flatten_columns=_G,separator='_',drop_levels=_A):
		"\n        Internal method to fetch stock board (lô chẵn) data.\n        \n        Args:\n            symbols_list (List[str]): List of stock symbols to fetch\n            show_log (bool): Show logging information (default: False)\n            flatten_columns (bool): Flatten hierarchical columns (default: True)\n            separator (str): Separator for flattened column names (default: '_')\n            drop_levels (int or list): Levels to drop during flattening (default: None)\n            \n        Returns:\n            pd.DataFrame: Stock board data with normalized columns\n        ";M=show_log;L=symbols_list;K='message_type';J='received_time';I='code';E='match';C='bid_ask';A='listing';N=f"{_TRADING_URL}price/symbols/getList";O=json.dumps({_N:L})
		if M:logger.info(f"Requested URL: {N} with query payload: {O}")
		try:P=send_request(N,headers=D.headers,method='POST',payload=json.loads(O),show_log=M,proxy_list=D.proxy_config.proxy_list,proxy_mode=D.proxy_config.proxy_mode,request_mode=D.proxy_config.request_mode)
		except Exception as G:logger.error(f"Failed to fetch price board data: {G}");raise
		if not P:raise ConnectionError('Tải dữ liệu không thành công hoặc không có dữ liệu trả về.')
		H=[]
		for F in P:
			try:R={A:F.get(_j,{}),_U:F.get(_U,{}),E:F.get(_V,{})};Q=flatten_data(R);D._process_bid_ask_data(F,Q);H.append(Q)
			except Exception as G:logger.warning(f"Error processing item in price_board: {G}");continue
		if not H:logger.warning(f"No valid data rows found for symbols: {L}");return pd.DataFrame()
		B=pd.DataFrame(H);B.columns=pd.MultiIndex.from_tuples([tuple(camel_to_snake(A)for A in A.split('_',1))for A in B.columns]);S=[(C,I),(C,_H),(C,_O),(C,J),(C,K),(C,_C),(C,'bid_prices'),(C,'ask_prices'),(A,I),(A,'exercise_price'),(A,'exercise_ratio'),(A,'maturity_date'),(A,'underlying_symbol'),(A,'issuer_name'),(A,J),(A,K),(A,'en_organ_name'),(A,'en_organ_short_name'),(A,'organ_short_name'),(A,_P),(E,I),(E,_H),(E,J),(E,K),(E,_C),(E,_O)];B=B.drop(columns=[A for A in S if A in B.columns]);B=B.rename(columns={'board':_D},level=1);D._normalize_exchange_code(B,(A,_D))
		if flatten_columns:B=D._flatten_price_board_columns(B,separator=separator,drop_levels=drop_levels)
		B.attrs[_Q]=_J;return B
	@agg_execution(_E)
	def price_board(self,symbols_list,board=_W,exchange=_F,show_log=_B,get_all=_B):
		"\n        Truy xuất bảng giá realtime cho danh sách mã chứng khoán.\n\n        Unified interface để lấy dữ liệu giá từ ba loại bảng giá:\n        - stock: Lô chẵn (giao dịch thông thường)\n        - odd_lot: Lô lẻ (giao dịch lô lẻ)\n        - put_through: Thỏa thuận (giao dịch thỏa thuận)\n\n        Args:\n            symbols_list (List[str]): Danh sách mã chứng khoán (VD: ['ACB', 'VNM', 'HPG']).\n            board (str): Loại bảng giá ('stock', 'odd_lot', 'put_through'). Mặc định 'stock'.\n            exchange (str): Sàn giao dịch ('HOSE', 'HNX', 'UPCOM'). Mặc định 'HOSE'.\n            show_log (bool): Hiển thị log debug.\n            get_all (bool): Nếu True, trả về tất cả các cột. Nếu False (mặc định), chỉ trả về các cột tiêu chuẩn.\n\n        Returns:\n            pd.DataFrame: DataFrame chứa thông tin giá realtime với các cột chuẩn hóa.\n            Mặc định chỉ trả về các cột tiêu chuẩn.\n            Sử dụng get_all=True để lấy tất cả các cột có sẵn.\n\n        Examples:\n            >>> trading = Trading('ACB')\n            >>> df = trading.price_board(['ACB', 'VNM', 'HPG'])  # Stock board (standard columns)\n            >>> df = trading.price_board(['ACB', 'VNM', 'HPG'], get_all=True)  # All columns\n            >>> df = trading.price_board(['AAA', 'AAM'], board='odd_lot')  # Odd-lot board\n            >>> df = trading.price_board(['SCR'], board='put_through')  # Put-through board\n\n        Raises:\n            ValueError: Nếu symbols_list trống hoặc board không hợp lệ.\n        ";K='odd_lot';I=get_all;F=exchange;E=show_log;D=board;C=self;B=symbols_list
		if not B:raise ValueError('symbols_list không được để trống.')
		J=[_W,K,'put_through']
		if D not in J:raise ValueError(f"board không hợp lệ. Các giá trị hợp lệ: {J}")
		B=[A.upper()for A in B]
		if D==_W:A=C._fetch_stock_board(B,show_log=E,flatten_columns=_G);G='lô chẵn';H=['listing_symbol',_i,'match_price','match_vol',_X,_Y,_k,'avg_match_price',_Z,_a]
		elif D==K:A=C.odd_lot(symbols_list=B,exchange=F,show_log=E);G='lô lẻ';H=_ODD_LOT_STANDARD_COLUMNS
		else:
			A=C.put_through(exchange=F,show_log=E)
			if len(A)>0 and B:A=A[A[_H].isin(B)].reset_index(drop=_G)
			G='thỏa thuận';H=_PUT_THROUGH_STANDARD_COLUMNS
		if len(A)>0:
			if not I:L=[B for B in H if B in A.columns];A=A[L]
			if _D in A.columns:A[_D]=A[_D].map(lambda x:_F if x=='HSX'else x if pd.notna(x)else x)
		A.attrs[_N]=B;A.attrs['board']=D;A.attrs[_D]=F;A.attrs[_Q]=_J;A.attrs['get_all']=I
		if E or C.show_log:logger.info(f"Truy xuất thành công bảng giá {G} cho {len(B)} mã chứng khoán.")
		return A
	@agg_execution(_E)
	def summary(self,resolution=_R,start=_A,end=_A,limit=100):
		"\n        Truy xuất thống kê giao dịch của mã chứng khoán được chọn.\n        \n        Args:\n            resolution (str): Time resolution for data (default: '1D')\n            start (str, optional): Start date in YYYY-mm-dd format\n            end (str, optional): End date in YYYY-mm-dd format\n            limit (int): Maximum number of records to return (default: 100)\n            \n        Returns:\n            pd.DataFrame: Trading summary data as DataFrame with snake_case columns\n        ";B=self;C,D=B._process_dates(start,end);E={_b:_REPORT_RESOLUTION.get(resolution,_c),_S:0,_T:limit}
		if C and D:E.update({_d:C,_e:D})
		F=B._fetch_data('price-history-summary',E);A=B._to_dataframe(F,[_K])
		if not A.empty and any(_f in A for A in A.columns):A.columns=A.columns.str.replace(_f,'fr',regex=_B)
		return A
	@agg_execution(_E)
	def price_history(self,resolution=_R,start=_A,end=_A,get_all=_B,limit=100):
		"\n        Retrieve price history data for the selected stock.\n        \n        Args:\n            resolution (str): Time resolution for data (default: '1D')\n            start (str, optional): Start date in YYYY-mm-dd format\n            end (str, optional): End date in YYYY-mm-dd format\n            get_all (bool, optional): Whether to get all records, including data for foreign trades, or not (default: False)\n            limit (int): Maximum number of records to return (default: 100)\n            \n        Returns:\n            pd.DataFrame: Price history data as DataFrame with snake_case columns\n        ";B=self;C,D=B._process_dates(start,end);E={_b:_REPORT_RESOLUTION.get(resolution,_c),_S:0,_T:limit}
		if C and D:E.update({_d:C,_e:D})
		F=B._fetch_data('price-history',E);A=B._to_dataframe(F,[_K,_g]);A.columns=A.columns.str.replace(_f,'fr',regex=_B);G=['id',_P,'stock_type',_l];H={_k:'open','close_price':'close','highest_price':'high','lowest_price':'low','total_match_volume':'matched_volume','total_match_value':'matched_value','total_deal_volume':'deal_volume','total_deal_value':'deal_value'};A=A.drop(columns=[B for B in G if B in A.columns])
		if _I in A.columns:A[_I]=pd.to_datetime(A[_I])
		if get_all is _B:A=A.drop(columns=[A for A in A.columns if'fr_'in A])
		A=A.rename(columns={B:C for(B,C)in H.items()if B in A.columns});return A
	@agg_execution(_E)
	def foreign_trade(self,resolution=_R,start=_A,end=_A,limit=100):A=self.price_history(resolution=resolution,start=start,end=end,get_all=_G,limit=limit);A=A[[_I]+[A for A in A.columns if A.startswith('fr_')]];return A
	@agg_execution(_E)
	def prop_trade(self,resolution=_R,start=_A,end=_A,limit=100):
		"\n        Retrieve proprietary trading history for the selected stock.\n        \n        Args:\n            resolution (str): Time resolution for data (default: '1D')\n            start (str, optional): Start date in YYYY-mm-dd format\n            end (str, optional): End date in YYYY-mm-dd format\n            limit (int): Maximum number of records to return (default: 100)\n            \n        Returns:\n            pd.DataFrame: Proprietary trading data as DataFrame with snake_case columns\n        ";B=self;C,D=B._process_dates(start,end);E={_b:_REPORT_RESOLUTION.get(resolution,_c),_S:0,_T:limit}
		if C and D:E.update({_d:C,_e:D})
		F=B._fetch_data('proprietary-history',E);A=B._to_dataframe(F,[_K,_g]);A.columns=A.columns.str.replace('proprietary','prop',regex=_B);G=['id',_P,_m,_l];A=A.drop(columns=[B for B in G if B in A.columns])
		if _I in A.columns:
			try:A[_I]=pd.to_datetime(A[_I])
			except Exception as H:logger.warning(f"Failed to convert trading_date to datetime: {H}")
		A=A.dropna(how='all');A=A.reset_index(drop=_G);return A
	@agg_execution(_E)
	def insider_deal(self,limit=100,lang='vi'):
		'\n        Retrieve insider transaction data for the selected stock.\n        \n        Args:\n            limit (int): Maximum number of records to return (default: 100)\n            \n        Returns:\n            pd.DataFrame: Insider transaction data as DataFrame with snake_case columns\n        ';C={_S:0,_T:limit};D=self._fetch_data('insider-transaction',C);A=self._to_dataframe(D,[_K,_g]);A=filter_columns_by_language(A,lang=lang);E=['id',_P,_m,'display_date1','display_date2','event_code','action_type_code','icb_code_lv1'];A=A.drop(columns=[B for B in E if B in A.columns]);F=['start_date','end_date','public_date']
		for B in F:
			if B in A.columns:
				try:A[B]=pd.to_datetime(A[B],errors=_h)
				except Exception as G:logger.warning(f"Failed to convert {B} to datetime: {G}")
		A=A.dropna(how='all');A=A.reset_index(drop=_G);return A
	@agg_execution(_E)
	def odd_lot(self,symbols_list=_A,exchange=_F,show_log=_B):
		"\n        Truy xuất dữ liệu giao dịch lô lẻ (odd-lot) cho danh sách mã chứng khoán.\n\n        Args:\n            symbols_list (List[str], optional): Danh sách mã chứng khoán. Nếu None, truy xuất toàn bộ sàn.\n            exchange (str): Sàn giao dịch ('HOSE', 'HNX', 'UPCOM'). Mặc định 'HOSE'.\n            show_log (bool): Hiển thị log debug.\n\n        Returns:\n            pd.DataFrame: Dữ liệu giao dịch lô lẻ với các cột chuẩn hóa.\n\n        Examples:\n            >>> trading = Trading('ACB')\n            >>> df = trading.odd_lot(symbols_list=['ACB', 'VNM'])\n            >>> df = trading.odd_lot(exchange='HOSE')\n\n        Raises:\n            ValueError: Nếu exchange không hợp lệ.\n        ";F=show_log;E=exchange;D=self;C=symbols_list;K=[_F,'HNX','UPCOM']
		if E not in K:raise ValueError(f"Exchange không hợp lệ. Các giá trị hợp lệ: {K}")
		L=_ODD_LOT_URL
		if C:C=[A.upper()for A in C];G={_N:C}
		else:G={_D:E}
		if F or D.show_log:logger.info(f"Requested URL: {L} with payload: {G}")
		try:H=send_request(L,headers=D.headers,method='POST',payload=json.loads(json.dumps(G)),show_log=F or D.show_log,proxy_list=D.proxy_config.proxy_list,proxy_mode=D.proxy_config.proxy_mode,request_mode=D.proxy_config.request_mode)
		except Exception as I:logger.error(f"Failed to fetch odd_lot data: {str(I)}");return pd.DataFrame()
		if not H or not isinstance(H,list):return pd.DataFrame()
		J=[]
		for M in H:
			try:
				B=M.get(_V,{})
				if not B:continue
				N={_H:M.get(_j,{}).get(_H),_L:B.get(_V),_M:B.get('matchVol'),_X:B.get(_X),_Y:B.get(_Y),'open':B.get('openPrice'),'avg_price':B.get('avgMatchPrice'),_Z:B.get('accumulatedVolume'),_a:B.get('accumulatedValue'),_O:B.get(_O),_C:B.get(_C)};J.append(N)
			except Exception as I:logger.warning(f"Error processing odd_lot item: {I}");continue
		if not J:logger.warning(f"No valid odd_lot data found for exchange {E}");return pd.DataFrame()
		A=pd.DataFrame(J);O=[B for B in _ODD_LOT_STANDARD_COLUMNS if B in A.columns];A=A[O]
		if _C in A.columns:A[_C]=pd.to_datetime(A[_C],errors=_h)
		if C:A.attrs[_N]=C
		A.attrs[_D]=E;A.attrs[_Q]=_J
		if F or D.show_log:
			if C:logger.info(f"Truy xuất thành công {len(A)} bản ghi giao dịch lô lẻ cho {len(C)} mã chứng khoán.")
			else:logger.info(f"Truy xuất thành công {len(A)} bản ghi giao dịch lô lẻ cho sàn {E}.")
		return A
	@agg_execution(_E)
	def put_through(self,exchange=_F,show_log=_B):
		"\n        Truy xuất dữ liệu giao dịch thỏa thuận (put-through) theo sàn.\n\n        Args:\n            exchange (str): Sàn giao dịch ('HOSE', 'HNX', 'UPCOM'). Mặc định 'HOSE'.\n            show_log (bool): Hiển thị log debug.\n\n        Returns:\n            pd.DataFrame: Dữ liệu giao dịch thỏa thuận với các cột chuẩn hóa.\n\n        Examples:\n            >>> trading = Trading('ACB')\n            >>> df = trading.put_through(exchange='HOSE')\n\n        Raises:\n            ValueError: Nếu exchange không hợp lệ.\n        ";E=show_log;D=exchange;C=self;I=[_F,'HNX','UPCOM']
		if D not in I:raise ValueError(f"Exchange không hợp lệ. Các giá trị hợp lệ: {I}")
		J=_PUT_THROUGH_URL;K={'group':D}
		if E or C.show_log:logger.info(f"Requested URL: {J} with params: {K}")
		try:F=send_request(J,headers=C.headers,method='GET',params=K,show_log=E or C.show_log,proxy_list=C.proxy_config.proxy_list,proxy_mode=C.proxy_config.proxy_mode,request_mode=C.proxy_config.request_mode)
		except Exception as G:logger.error(f"Failed to fetch put_through data: {str(G)}");return pd.DataFrame()
		if not F or not isinstance(F,list):return pd.DataFrame()
		H=[]
		for B in F:
			try:L={_H:B.get(_H),_L:B.get('ptMatchPrice'),_M:B.get('ptMatchVolume'),'change':B.get('ptChange'),'change_percent':B.get('ptChangePercent'),'match_value':B.get('ptMatchValue'),_Z:B.get('ptAccumulatedVolume'),_a:B.get('ptAccumulatedValue'),_C:B.get(_C)};H.append(L)
			except Exception as G:logger.warning(f"Error processing put_through item: {G}");continue
		if not H:logger.warning(f"No valid put_through data found for exchange {D}");return pd.DataFrame()
		A=pd.DataFrame(H);M=[B for B in _PUT_THROUGH_STANDARD_COLUMNS if B in A.columns];A=A[M]
		if _C in A.columns:A[_C]=pd.to_datetime(A[_C],errors=_h)
		A.attrs[_D]=D;A.attrs[_Q]=_J
		if E or C.show_log:logger.info(f"Truy xuất thành công {len(A)} bản ghi giao dịch thỏa thuận cho sàn {D}.")
		return A
from vnstock_data.core.registry import ProviderRegistry
ProviderRegistry.register('trading','vci',Trading)