#!/usr/bin/env python3
"""
Web Scraper for secondhandwatch.id
Scrapes watch product information and exports to JSON format
"""

import requests
from bs4 import BeautifulSoup
import json
import time
import re
import argparse
from datetime import datetime
from urllib.parse import urljoin, urlparse
import logging

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class SecondHandWatchScraper:
    def __init__(self):
        self.base_url = "https://secondhandwatch.id"
        self.shop_url = "https://secondhandwatch.id/shop/"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        self.products = []
        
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
        
        # Find product links - they appear to be in the format /product/...
        product_links = soup.find_all('a', href=True)
        for link in product_links:
            href = link.get('href')
            if href and '/product/' in href:
                full_url = urljoin(self.base_url, href)
                if full_url not in product_urls:
                    product_urls.append(full_url)
        
        logger.info(f"Found {len(product_urls)} product URLs on page: {page_url}")
        return product_urls
    
    def get_all_product_urls(self):
        """Get all product URLs from all pages with pagination"""
        all_product_urls = []
        page_num = 1
        
        while True:
            if page_num == 1:
                page_url = self.shop_url
            else:
                page_url = f"{self.shop_url}page/{page_num}/"
            
            logger.info(f"Scraping page {page_num}: {page_url}")
            product_urls = self.extract_product_urls_from_shop_page(page_url)
            
            if not product_urls:
                logger.info(f"No products found on page {page_num}. Stopping pagination.")
                break
            
            all_product_urls.extend(product_urls)
            page_num += 1
            
            # Add delay between requests
            time.sleep(1)
        
        # Remove duplicates
        all_product_urls = list(set(all_product_urls))
        logger.info(f"Total unique product URLs found: {len(all_product_urls)}")
        return all_product_urls
    
    def extract_price(self, price_text):
        """Extract numeric price from IDR format"""
        if not price_text:
            return None
        
        # Handle both string and BeautifulSoup element
        if hasattr(price_text, 'get_text'):
            price_text = price_text.get_text(strip=True)
        
        # Remove 'Rp' and any non-digit characters except dots
        price_clean = re.sub(r'[^\d.]', '', str(price_text).replace('Rp', ''))
        
        # Remove dots (thousand separators) and convert to int
        try:
            price_clean = price_clean.replace('.', '')
            return int(price_clean) if price_clean else None
        except ValueError:
            return None
    
    def extract_year_from_text(self, text):
        """Extract year from text"""
        if not text:
            return None
        
        # Look for 4-digit years (1900-2099)
        year_match = re.search(r'\b(19|20)\d{2}\b', text)
        if year_match:
            return int(year_match.group())
        return None
    
    def determine_condition(self, categories, description):
        """Determine condition from categories and description"""
        if not categories:
            categories = []
        
        categories_text = ' '.join(categories).lower()
        description_text = (description or '').lower()
        
        if 'unworn' in categories_text or 'new' in description_text:
            return 'new'
        elif 'pre-owned' in categories_text:
            return 'pre-owned'
        else:
            return None
    
    def extract_completeness(self, description):
        """Extract completeness information from description"""
        if not description:
            return None
        
        description_lower = description.lower()
        
        if 'fullset' in description_lower and 'box' in description_lower and 'papers' in description_lower:
            return 'Fullset (box & papers)'
        elif 'box' in description_lower and 'papers' in description_lower:
            return 'Box & papers'
        elif 'box' in description_lower:
            return 'Box only'
        elif 'papers' in description_lower:
            return 'Papers only'
        else:
            return None
    
    def extract_reference(self, description):
        """Extract reference number from description"""
        if not description:
            return None
        
        # More comprehensive regex that captures dots, spaces, and various characters
        # This will capture patterns like: RM 67-01, 26568IM.OO.A004CA.01, 511.NX.7170.LR, PAM088
        ref_patterns = [
            # Standard "Ref" pattern with comprehensive character set including dots and spaces
            r'Ref\s*([A-Za-z0-9\-/\.\s]+?)(?:\s|$|Size|mm|dial|case|Automatic|Manual|Quartz)',
            # Brand-specific patterns without "Ref" prefix
            r'\bRM\s+(\d+[\w\-\.]*)\b',        # Richard Mille with space: RM 004-V2, RM 67-01
            r'MilleRM\s*(\d+[\w\-\.]*)\b',     # Richard Mille without space: MilleRM 004-V2
            r'\bRM(\d+[\w\-\.]*)\b',           # Richard Mille no space: RM004-V2
            r'\bPAM\s*(\d{2,}[\w]*)\b',        # Panerai: PAM088, PAM 088, PAM00088 (at least 2 digits, optional space)
            r'\b(\d+[A-Z]*\.[\w\.]+[\w])\b',   # Audemars Piguet: 26568IM.OO.A004CA.01
            r'\b(\d{3,}\.[\w\.]+[\w])\b',      # Hublot: 511.NX.7170.LR (at least 3 digits start)
        ]
        
        for pattern in ref_patterns:
            ref_match = re.search(pattern, description, re.IGNORECASE)
            if ref_match:
                ref_number = ref_match.group(1).strip()
                
                # For RM patterns, add "RM " prefix if not already there
                if 'RM' in pattern and not ref_number.startswith('RM'):
                    ref_number = f"RM {ref_number}"
                    
                # For Panerai patterns, add "PAM" prefix if not already there
                if 'PAM' in pattern and not ref_number.startswith('PAM'):
                    ref_number = f"PAM{ref_number}"
                
                # Clean up common suffixes but preserve the core reference
                ref_number = re.sub(r'\s+(Size|mm|dial|case|Automatic|Manual|Quartz).*$', '', ref_number, flags=re.IGNORECASE).strip()
                
                # Additional cleaning for specific cases
                if ref_number and len(ref_number) > 2:  # Avoid too short references
                    return ref_number
        
        return None
    
    def scrape_product_details(self, product_url):
        """Scrape detailed information from a product page"""
        content = self.get_page_content(product_url)
        if not content:
            return None
        
        soup = BeautifulSoup(content, 'html.parser')
        
        # Extract basic information
        brand = None
        description = None
        price_idr = None
        categories = []
        full_description = None
        
        # Brand - from breadcrumb or brand link
        brand_link = soup.find('a', href=lambda x: x and '/brand/' in x)
        if brand_link:
            brand = brand_link.get_text(strip=True)
        
        # Product title/description
        title_element = soup.find('h1') or soup.find('title')
        if title_element:
            description = title_element.get_text(strip=True)
        
        # Price - Look for price elements more specifically
        price_idr = None
        
        # Try different selectors for price
        price_selectors = [
            'span.woocommerce-Price-amount',
            '.price .woocommerce-Price-amount',
            '.price',
            'span.amount'
        ]
        
        for selector in price_selectors:
            price_element = soup.select_one(selector)
            if price_element:
                price_text = price_element.get_text(strip=True)
                price_idr = self.extract_price(price_text)
                if price_idr:
                    break
        
        # If still no price found, search in all text
        if not price_idr:
            # Look for price in page text
            page_text = soup.get_text()
            price_matches = re.findall(r'Rp\s*[\d.,]+', page_text)
            for price_text in price_matches:
                price_idr = self.extract_price(price_text)
                if price_idr:
                    break
        
        # Categories - look for links in product categories
        category_links = soup.find_all('a', href=lambda x: x and '/product-category/' in x)
        for link in category_links:
            categories.append(link.get_text(strip=True))
        
        # Full description from description section
        desc_section = soup.find('div', {'id': 'tab-description'}) or soup.find('div', class_='woocommerce-tabs')
        if desc_section:
            full_description = desc_section.get_text(strip=True)
        
        # If no full description found, try to get it from other elements
        if not full_description:
            # Look for description in various containers
            possible_desc = soup.find('div', class_='woocommerce-product-details__short-description')
            if possible_desc:
                full_description = possible_desc.get_text(strip=True)
        
        # Extract detailed information
        reference = self.extract_reference(full_description or description)
        year = self.extract_year_from_text(description)
        condition = self.determine_condition(categories, full_description or description)
        completeness = self.extract_completeness(full_description or description)
        
        # Create timestamp
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        
        product_data = {
            "brand": brand,
            "reference": reference,
            "description": description,
            "condition": condition,
            "product_url": product_url,
            "price_usd": None,
            "price_idr": price_idr,
            "completeness": completeness,
            "year": year,
            "scraped_from": "https://secondhandwatch.id/",
            "scraped_at": timestamp,
            "product_type": "watches",
            "created": timestamp
        }
        
        return product_data
    
    def scrape_all_products(self):
        """Main scraping function"""
        logger.info("Starting to scrape secondhandwatch.id...")
        
        # Get all product URLs
        product_urls = self.get_all_product_urls()
        
        if not product_urls:
            logger.error("No product URLs found!")
            return
        
        logger.info(f"Starting to scrape {len(product_urls)} products...")
        
        scraped_count = 0
        for i, product_url in enumerate(product_urls, 1):
            logger.info(f"Scraping product {i}/{len(product_urls)}: {product_url}")
            
            product_data = self.scrape_product_details(product_url)
            
            if product_data:
                self.products.append(product_data)
                scraped_count += 1
                logger.info(f"Successfully scraped: {product_data.get('description', 'Unknown')}")
            else:
                logger.warning(f"Failed to scrape product: {product_url}")
            
            # Add delay between requests
            time.sleep(1)
        
        logger.info(f"Scraping completed! Successfully scraped {scraped_count} out of {len(product_urls)} products.")
    
    def save_to_json(self, filename='watches_data.json'):
        """Save scraped data to JSON file"""
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(self.products, f, ensure_ascii=False, indent=2)
            logger.info(f"Data saved to {filename}")
        except Exception as e:
            logger.error(f"Error saving data to JSON: {e}")

def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Scrape watch products from secondhandwatch.id',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  python main.py                           # Default output: watches_data.json
  python main.py --output custom.json     # Custom filename
  python main.py --output rolex_data.json # Specific brand data filename
        '''
    )
    
    parser.add_argument(
        '--output', '-o',
        type=str,
        default='watches_data.json',
        help='Output JSON filename (default: watches_data.json)'
    )
    
    return parser.parse_args()

def main():
    """Main execution function"""
    # Parse command line arguments
    args = parse_arguments()
    
    # Validate output filename
    output_filename = args.output
    if not output_filename.endswith('.json'):
        output_filename += '.json'
    
    print(f"🚀 Starting secondhandwatch.id scraper...")
    print(f"📁 Output file: {output_filename}")
    print("="*60)
    
    scraper = SecondHandWatchScraper()
    
    try:
        scraper.scrape_all_products()
        scraper.save_to_json(output_filename)
        
        print(f"\n🎉 Scraping completed successfully!")
        print(f"📊 Total products scraped: {len(scraper.products)}")
        print(f"💾 Data saved to: {output_filename}")
        
        # Print sample data
        if scraper.products:
            print(f"\n📋 Sample product data:")
            print(json.dumps(scraper.products[0], indent=2, ensure_ascii=False))
            
    except KeyboardInterrupt:
        logger.info("Scraping interrupted by user")
        if scraper.products:
            partial_filename = f"partial_{output_filename}"
            scraper.save_to_json(partial_filename)
            print(f"⚠️  Partial data saved to {partial_filename} with {len(scraper.products)} products")
    except Exception as e:
        logger.error(f"An error occurred: {e}")

if __name__ == "__main__":
    main()