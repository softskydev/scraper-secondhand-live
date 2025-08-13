#!/usr/bin/env python3
"""
Web Scraper for secondhandwatch.id
Scrapes watch product information and exports to JSON format.

This final version includes brand name normalization to ensure consistency
(e.g., 'PaneraiLuminor' becomes 'Panerai').
"""

import requests
from bs4 import BeautifulSoup
import json
import time
import re
import argparse
from datetime import datetime
from urllib.parse import urljoin, urlparse, urlunparse
import logging

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class SecondHandWatchScraper:
    def __init__(self, start_url):
        """
        Initializes the scraper with a specific starting URL.
        """
        self.base_url = "https://secondhandwatch.id"
        self.start_url = start_url
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        self.products = []
        # List of standard brand names for normalization
        self.standard_brands = [
            "Panerai", "Rolex", "Audemars Piguet", "Patek Philippe", 
            "Richard Mille", "Hublot", "IWC", "Omega", "Tag Heuer"
        ]

    def _normalize_brand_name(self, extracted_brand):
        """
        Normalizes variations like 'PaneraiLuminor' to 'Panerai'.
        """
        if not extracted_brand:
            return "Unknown Brand"

        brand_lower = extracted_brand.lower()
        for standard_brand in self.standard_brands:
            if brand_lower.startswith(standard_brand.lower()):
                return standard_brand  # Return the standardized, properly cased name

        # If no match is found, return the original extracted string
        return extracted_brand

    def get_page_content(self, url):
        """Get page content with error handling"""
        try:
            response = self.session.get(url, timeout=30)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            logger.error(f"Error fetching {url}: {e}")
            return None

    def extract_product_urls_from_shop_page(self, page_url):
        """Extract all product URLs from a shop page"""
        content = self.get_page_content(page_url)
        if not content:
            return []

        soup = BeautifulSoup(content, 'html.parser')
        product_urls = []
        
        product_links = soup.select('ul.products a.woocommerce-LoopProduct-link')
        
        if not product_links:
            product_links = soup.find_all('a', href=lambda href: href and '/product/' in href)

        for link in product_links:
            href = link.get('href')
            if href:
                full_url = urljoin(self.base_url, href)
                if full_url not in product_urls:
                    product_urls.append(full_url)

        logger.info(f"Found {len(product_urls)} product URLs on page: {page_url}")
        return product_urls

    def _get_next_page_url(self, current_url, page_num):
        """
        Constructs the URL for the next page, preserving query parameters.
        """
        if page_num == 1:
            return self.start_url

        parts = urlparse(self.start_url)
        path = parts.path
        
        if not path.endswith('/'):
            path += '/'
        new_path = f"{path}page/{page_num}/"
        
        next_page_url = urlunparse((
            parts.scheme, parts.netloc, new_path,
            parts.params, parts.query, parts.fragment
        ))
        return next_page_url

    def get_all_product_urls(self):
        """Get all product URLs from all pages with pagination"""
        all_product_urls = []
        page_num = 1

        while True:
            page_url = self._get_next_page_url(self.start_url, page_num)
            
            logger.info(f"Scraping shop page {page_num}: {page_url}")
            product_urls = self.extract_product_urls_from_shop_page(page_url)
            
            if not product_urls:
                logger.info(f"No new products found on page {page_num}. Stopping pagination.")
                break

            new_urls_found = [url for url in product_urls if url not in all_product_urls]
            if not new_urls_found:
                 logger.info(f"No new unique products found on page {page_num}. Stopping pagination.")
                 break
            
            all_product_urls.extend(new_urls_found)
            page_num += 1
            time.sleep(1)

        logger.info(f"Total unique product URLs found: {len(all_product_urls)}")
        return all_product_urls

    def extract_price(self, price_text):
        """Extract numeric price from IDR format"""
        if not price_text: return None
        if hasattr(price_text, 'get_text'): price_text = price_text.get_text(strip=True)
        price_clean = re.sub(r'[^\d]', '', str(price_text))
        try:
            return int(price_clean) if price_clean else None
        except (ValueError, TypeError):
            return None

    def extract_year_from_text(self, text):
        """Extract year from text"""
        if not text: return None
        year_match = re.search(r'\b(19[89]\d|20\d{2})\b', text)
        return int(year_match.group()) if year_match else None

    def determine_condition(self, categories, description):
        """Determine condition from categories and description"""
        full_text = ' '.join(categories).lower() + ' ' + (description or '').lower()
        if 'unworn' in full_text or 'brand new' in full_text: return 'New'
        if 'pre-owned' in full_text or 'used' in full_text: return 'Pre-owned'
        return 'Not specified'

    def extract_completeness(self, description):
        """Extract completeness information from description"""
        if not description: return 'Not specified'
        desc_lower = description.lower()
        if 'full set' in desc_lower or 'fullset' in desc_lower: return 'Full Set'
        if 'box and paper' in desc_lower or 'box & paper' in desc_lower: return 'Box and Papers'
        if 'box only' in desc_lower: return 'Box Only'
        if 'paper only' in desc_lower or 'papers only' in desc_lower: return 'Papers Only'
        return 'Not specified'

    def extract_reference(self, description):
        """Extract reference number from description. Refined for better matching."""
        if not description: return None
            
        pam_match = re.search(r'\b(PAM\s*\d{3,5})\b', description, re.IGNORECASE)
        if pam_match: return pam_match.group(1).upper().replace(" ", "")

        ref_patterns = [
            r'Ref\s*:\s*([A-Za-z0-9\-/\.]+)', r'\b([A-Z]{1,3}\s*\d+[\w\-\.]*)\b',
            r'\b(\d{3,}\.[\w\.]+\.[\w\.]+)\b'
        ]
        for pattern in ref_patterns:
            ref_match = re.search(pattern, description, re.IGNORECASE)
            if ref_match:
                ref_number = ref_match.group(1).strip()
                if not ref_number.isdigit() or len(ref_number) > 4: return ref_number
        return None

    def scrape_product_details(self, product_url):
        """Scrape detailed information from a product page"""
        content = self.get_page_content(product_url)
        if not content: return None
        
        soup = BeautifulSoup(content, 'html.parser')
        
        title_element = soup.find('h1', class_='product_title')
        description = title_element.get_text(strip=True) if title_element else None
        
        # --- Brand Extraction and Normalization ---
        brand_element = soup.select_one('.woocommerce-breadcrumb a[href*="/brand/"]')
        extracted_brand = brand_element.get_text(strip=True) if brand_element else None
        
        if not extracted_brand and description:
            extracted_brand = description.split(' ')[0]
        
        # Use the normalization method to clean the brand name
        normalized_brand = self._normalize_brand_name(extracted_brand)
        # --- End of Brand Logic ---

        price_element = soup.select_one('p.price .woocommerce-Price-amount.amount')
        price_idr = self.extract_price(price_element)
        if not price_idr:
            price_element = soup.select_one('.price')
            price_idr = self.extract_price(price_element)

        desc_container = soup.select_one('.woocommerce-Tabs-panel--description')
        full_description = desc_container.get_text(strip=True, separator=' ') if desc_container else description
        
        category_elements = soup.select('a[href*="/product-category/"]')
        categories = [cat.get_text(strip=True) for cat in category_elements]
        combined_text = f"{description} {full_description}"
        
        product_data = {
            "brand": normalized_brand, # Use the cleaned brand name
            "reference": self.extract_reference(combined_text),
            "description": description,
            "condition": self.determine_condition(categories, combined_text),
            "product_url": product_url,
            "price_usd": None,
            "price_idr": price_idr,
            "completeness": self.extract_completeness(combined_text),
            "year": self.extract_year_from_text(combined_text),
            "scraped_from": self.base_url,
            "scraped_at": datetime.now().isoformat(),
            "product_type": "watches",
        }
        return product_data

    def scrape_all_products(self):
        """Main scraping function"""
        logger.info(f"Starting to scrape from: {self.start_url}")
        product_urls = self.get_all_product_urls()
        
        if not product_urls:
            logger.warning("No product URLs found! Check the start URL and page structure.")
            return

        logger.info(f"Found {len(product_urls)} products. Starting detail scraping...")
        for i, product_url in enumerate(product_urls, 1):
            logger.info(f"Scraping product {i}/{len(product_urls)}: {product_url}")
            try:
                product_data = self.scrape_product_details(product_url)
                if product_data:
                    self.products.append(product_data)
                    logger.info(f"Successfully scraped: {product_data.get('brand')} - {product_data.get('description', 'N/A')}")
                else:
                    logger.warning(f"Failed to scrape data from product page: {product_url}")
            except Exception as e:
                logger.error(f"An unexpected error occurred while scraping {product_url}: {e}")
            time.sleep(0.5)

        logger.info(f"Scraping completed! Successfully scraped {len(self.products)} products.")

    def save_to_json(self, filename='watches_data.json'):
        """Save scraped data to JSON file"""
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(self.products, f, ensure_ascii=False, indent=4)
            logger.info(f"Data successfully saved to {filename}")
        except IOError as e:
            logger.error(f"Error saving data to JSON file {filename}: {e}")

def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Scrape watch products from secondhandwatch.id',
        formatter_class=argparse.RawTextHelpFormatter,
        epilog='''
Examples:
  # Scrape Panerai watches and save to panerai.json
  python main_final.py --url "https://secondhandwatch.id/shop/?brand=panerai" --output panerai.json

  # Scrape all watches (default behavior)
  python main_final.py

  # Scrape a different brand
  python main_final.py --url "https://secondhandwatch.id/shop/?brand=rolex" -o rolex.json
        '''
    )
    parser.add_argument('--url', type=str, default='https://secondhandwatch.id/shop/', help='The starting shop URL to scrape.')
    parser.add_argument('--output', '-o', type=str, default='watches_data.json', help='Output JSON filename.')
    return parser.parse_args()

def main():
    """Main execution function"""
    args = parse_arguments()
    output_filename = args.output
    if not output_filename.endswith('.json'):
        output_filename += '.json'

    print("="*60 + "\n🚀 Starting secondhandwatch.id Scraper\n" + f"🎯 Target URL: {args.url}\n" + f"📁 Output file: {output_filename}\n" + "="*60)

    scraper = SecondHandWatchScraper(start_url=args.url)
    
    try:
        scraper.scrape_all_products()
        if scraper.products:
            scraper.save_to_json(output_filename)
            print("\n🎉 Scraping completed successfully!")
            print(f"📊 Total products scraped: {len(scraper.products)}")
            print("\n📋 Sample of the first product scraped:")
            print(json.dumps(scraper.products[0], indent=2, ensure_ascii=False))
        else:
            print("\n⚠️ Scraping finished, but no products were found or saved.")

    except KeyboardInterrupt:
        logger.warning("\nScraping interrupted by user.")
        if scraper.products:
            partial_filename = f"partial_{output_filename}"
            scraper.save_to_json(partial_filename)
            print(f"💾 Partial data for {len(scraper.products)} products saved to {partial_filename}")
    except Exception as e:
        logger.critical(f"A critical error stopped the script: {e}", exc_info=True)

if __name__ == "__main__":
    main()