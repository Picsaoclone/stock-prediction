"""
News Crawler Module using vnstock_news
Crawl news from Vietnamese finance and real estate sources
+ YouTube video crawler for stock market channels
"""
import pandas as pd
import requests
from datetime import datetime, timedelta
import logging

# Setup logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class NewsCrawler:
    """Wrapper for vnstock_news to crawl finance and real estate news"""

    def _get_vnstock_news_crawler(self):
        try:
            from vnstock_news import Crawler  # type: ignore

            return Crawler
        except Exception as e:
            logger.warning(f"⚠️ vnstock_news không khả dụng (lazy import): {e}")
            return None
    
    # Finance news sources
    FINANCE_SITES = ['cafef', 'vietstock', 'baodautu', 'vneconomy']
    
    # Real estate news sources  
    REALESTATE_SITES = ['cafef', 'baodautu', 'plo', 'dddn']
    
    def __init__(self):
        self.cache = {}
        
    def get_finance_news(self, limit=10):
        """Get latest finance/stock market news"""
        try:
            Crawler = self._get_vnstock_news_crawler()
            if Crawler is None:
                return []

            all_articles = []
            
            for site in self.FINANCE_SITES[:2]:  # Limit to 2 sites for speed
                try:
                    logger.info(f"Fetching news from {site}...")
                    crawler = Crawler(site_name=site)
                    articles = crawler.get_articles_from_feed(limit_per_feed=limit)
                    
                    # Add source info
                    for article in articles:
                        article['source'] = site
                        article['category'] = 'finance'
                    
                    all_articles.extend(articles)
                    logger.info(f"✅ Got {len(articles)} articles from {site}")
                    
                except Exception as e:
                    logger.error(f"Error fetching from {site}: {e}")
                    continue
            
            # Sort by publish_time
            if all_articles:
                df = pd.DataFrame(all_articles)
                if 'publish_time' in df.columns:
                    df['publish_time'] = pd.to_datetime(df['publish_time'], errors='coerce')
                    df = df.sort_values('publish_time', ascending=False)
                
                return df.head(limit).to_dict('records')
            
            return []
            
        except Exception as e:
            logger.error(f"Error in get_finance_news: {e}")
            return []
    
    def get_realestate_news(self, limit=10):
        """Get latest real estate news"""
        try:
            Crawler = self._get_vnstock_news_crawler()
            if Crawler is None:
                return []

            all_articles = []
            
            for site in self.REALESTATE_SITES[:2]:  # Limit to 2 sites
                try:
                    logger.info(f"Fetching real estate news from {site}...")
                    crawler = Crawler(site_name=site)
                    articles = crawler.get_articles_from_feed(limit_per_feed=limit)
                    
                    # Filter for real estate keywords
                    realestate_keywords = ['bất động sản', 'nhà đất', 'căn hộ', 'biệt thự', 
                                          'xây dựng', 'sửa chữa', 'thi công']
                    
                    for article in articles:
                        title_lower = article.get('title', '').lower()
                        desc_lower = article.get('short_description', '').lower()
                        
                        # Check if article is about real estate
                        if any(keyword in title_lower or keyword in desc_lower 
                               for keyword in realestate_keywords):
                            article['source'] = site
                            article['category'] = 'realestate'
                            all_articles.append(article)
                    
                    logger.info(f"✅ Got {len(all_articles)} real estate articles from {site}")
                    
                except Exception as e:
                    logger.error(f"Error fetching from {site}: {e}")
                    continue
            
            # Sort by publish_time
            if all_articles:
                df = pd.DataFrame(all_articles)
                if 'publish_time' in df.columns:
                    df['publish_time'] = pd.to_datetime(df['publish_time'], errors='coerce')
                    df = df.sort_values('publish_time', ascending=False)
                
                return df.head(limit).to_dict('records')
            
            return []
            
        except Exception as e:
            logger.error(f"Error in get_realestate_news: {e}")
            return []
    
    def get_all_news(self, finance_limit=6, realestate_limit=6):
        """Get both finance and real estate news"""
        return {
            'finance': self.get_finance_news(finance_limit),
            'realestate': self.get_realestate_news(realestate_limit)
        }


class VideoCrawler:
    """Crawl stock market videos using YouTube Data API v3"""
    
    YOUTUBE_API_KEY = 'AIzaSyDOpym1qAAyNK9WHg2X3RJKa54fDhgb-r8'
    SEARCH_URL = 'https://www.googleapis.com/youtube/v3/search'
    
    # Search queries to find relevant Vietnamese stock market videos
    SEARCH_QUERIES = [
        'chứng khoán hôm nay',
        'nhận định thị trường chứng khoán',
        'phân tích chứng khoán Việt Nam',
    ]
    
    def __init__(self):
        self.cache = {}
        self.cache_time = None
        self.cache_ttl = timedelta(minutes=30)
    
    def _search_youtube(self, query, max_results=6):
        """Search YouTube using Data API v3"""
        videos = []
        try:
            params = {
                'part': 'snippet',
                'q': query,
                'type': 'video',
                'order': 'date',
                'maxResults': max_results,
                'regionCode': 'VN',
                'relevanceLanguage': 'vi',
                'key': self.YOUTUBE_API_KEY,
            }
            resp = requests.get(self.SEARCH_URL, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            
            for item in data.get('items', []):
                vid = item['id'].get('videoId', '')
                snippet = item.get('snippet', {})
                thumbs = snippet.get('thumbnails', {})
                thumb_url = (thumbs.get('high') or thumbs.get('medium') or thumbs.get('default') or {}).get('url', '')
                
                if vid:
                    videos.append({
                        'video_id': vid,
                        'title': snippet.get('title', ''),
                        'description': snippet.get('description', '')[:200],
                        'thumbnail': thumb_url or f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg',
                        'url': f'https://www.youtube.com/watch?v={vid}',
                        'embed_url': f'https://www.youtube.com/embed/{vid}',
                        'channel': snippet.get('channelTitle', 'YouTube'),
                        'channel_id': snippet.get('channelId', ''),
                        'publish_time': snippet.get('publishedAt', ''),
                    })
            
            logger.info(f"✅ YouTube API: Got {len(videos)} videos for '{query}'")
        except Exception as e:
            logger.warning(f"⚠️ YouTube API error for '{query}': {e}")
        
        return videos
    
    def get_stock_videos(self, limit=12):
        """Get latest stock market videos via YouTube API"""
        if self.cache.get('videos') and self.cache_time:
            if datetime.now() - self.cache_time < self.cache_ttl:
                logger.info("📦 Using cached videos")
                return self.cache['videos'][:limit]
        
        all_videos = []
        seen_ids = set()
        
        for query in self.SEARCH_QUERIES:
            videos = self._search_youtube(query, max_results=6)
            for v in videos:
                if v['video_id'] not in seen_ids:
                    seen_ids.add(v['video_id'])
                    all_videos.append(v)
        
        # Sort newest first
        try:
            all_videos.sort(key=lambda v: v.get('publish_time', ''), reverse=True)
        except Exception:
            pass
        
        self.cache['videos'] = all_videos
        self.cache_time = datetime.now()
        
        return all_videos[:limit]
    
    def search_videos(self, keyword='chứng khoán hôm nay', limit=8):
        """Search videos by keyword via YouTube API"""
        cache_key = f'search_{keyword}'
        if self.cache.get(cache_key) and self.cache_time:
            if datetime.now() - self.cache_time < self.cache_ttl:
                return self.cache[cache_key][:limit]
        
        videos = self._search_youtube(keyword, max_results=limit)
        self.cache[cache_key] = videos
        self.cache_time = datetime.now()
        return videos[:limit]


# Singleton instances
news_crawler = NewsCrawler()
video_crawler = VideoCrawler()
