"""
Professional PDF Report Generator for Ad Analysis
Formats ad generation results into a beautiful PDF with embedded images
"""

import os
import io
import requests
from datetime import datetime
from typing import Dict, Any, List
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak,
    Table, TableStyle, KeepTogether
)
from reportlab.pdfgen import canvas
from PIL import Image as PILImage
from supabase import create_client, Client


class PDFReportGenerator:
    """Generate professional PDF reports from ad analysis data"""

    def __init__(self, supabase_url: str, supabase_key: str):
        self.supabase: Client = create_client(supabase_url, supabase_key)
        self.styles = getSampleStyleSheet()
        self._setup_custom_styles()

    def _setup_custom_styles(self):
        """Setup custom paragraph styles for the report"""
        # Main Title
        self.styles.add(ParagraphStyle(
            name='CustomTitle',
            parent=self.styles['Heading1'],
            fontSize=24,
            textColor=colors.HexColor('#2C3E50'),
            spaceAfter=30,
            alignment=TA_CENTER,
            fontName='Helvetica-Bold'
        ))

        # Section Header
        self.styles.add(ParagraphStyle(
            name='SectionHeader',
            parent=self.styles['Heading2'],
            fontSize=16,
            textColor=colors.HexColor('#E67E22'),
            spaceAfter=12,
            spaceBefore=20,
            fontName='Helvetica-Bold'
        ))

        # Subsection Header
        self.styles.add(ParagraphStyle(
            name='SubsectionHeader',
            parent=self.styles['Heading3'],
            fontSize=13,
            textColor=colors.HexColor('#2C3E50'),
            spaceAfter=8,
            spaceBefore=12,
            fontName='Helvetica-Bold'
        ))

        # Body text
        self.styles.add(ParagraphStyle(
            name='CustomBody',
            parent=self.styles['BodyText'],
            fontSize=10,
            textColor=colors.HexColor('#2C3E50'),
            spaceAfter=8,
            alignment=TA_JUSTIFY,
            fontName='Helvetica'
        ))

        # Metadata text
        self.styles.add(ParagraphStyle(
            name='Metadata',
            parent=self.styles['BodyText'],
            fontSize=9,
            textColor=colors.HexColor('#7F8C8D'),
            spaceAfter=6,
            fontName='Helvetica'
        ))

    def _download_image(self, url: str) -> io.BytesIO:
        """Download image from URL and return as BytesIO"""
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        return io.BytesIO(response.content)

    def _add_image_to_story(self, story: List, image_url: str, max_width: float = 5*inch, max_height: float = 4*inch):
        """Download and add image to PDF story"""
        try:
            img_data = self._download_image(image_url)

            # Get image dimensions
            pil_img = PILImage.open(img_data)
            img_width, img_height = pil_img.size

            # Calculate aspect ratio
            aspect = img_height / float(img_width)

            # Resize to fit
            if img_width > max_width / 72:
                width = max_width
                height = width * aspect
            else:
                width = img_width
                height = img_height

            if height > max_height:
                height = max_height
                width = height / aspect

            # Reset BytesIO position
            img_data.seek(0)

            # Add image
            img = Image(img_data, width=width, height=height)
            story.append(img)
            story.append(Spacer(1, 12))

        except Exception as e:
            error_text = Paragraph(
                f"<i>Image could not be loaded: {str(e)[:50]}...</i>",
                self.styles['Metadata']
            )
            story.append(error_text)
            story.append(Spacer(1, 12))

    def generate_report(self, result_data: Dict[str, Any], output_filename: str) -> str:
        """
        Generate PDF report from ad generation result

        Args:
            result_data: The ad generation result dictionary
            output_filename: Name for the PDF file

        Returns:
            Local path to generated PDF
        """
        # Create temp directory if it doesn't exist
        import tempfile
        temp_dir = tempfile.gettempdir()
        pdf_path = os.path.join(temp_dir, output_filename)

        doc = SimpleDocTemplate(
            pdf_path,
            pagesize=letter,
            rightMargin=72,
            leftMargin=72,
            topMargin=72,
            bottomMargin=18
        )

        story = []

        # Title
        story.append(Paragraph("MetaFlow Ad Analysis Report", self.styles['CustomTitle']))
        story.append(Spacer(1, 12))

        # Metadata section
        metadata = result_data.get('metadata', {})
        story.append(Paragraph("Campaign Overview", self.styles['SectionHeader']))

        meta_data = [
            ['Generated:', metadata.get('timestamp', 'N/A')],
            ['Keyword:', metadata.get('base_keyword', 'N/A')],
            ['Company:', metadata.get('company_name', 'N/A')],
            ['Platforms:', ', '.join(metadata.get('platforms', []))],
            ['Languages:', ', '.join(metadata.get('languages', []))],
            ['Ads Discovered:', str(metadata.get('total_ads_discovered', 0))],
            ['Ads Processed:', str(metadata.get('total_ads_processed', 0))],
        ]

        meta_table = Table(meta_data, colWidths=[2*inch, 4*inch])
        meta_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#2C3E50')),
            ('TEXTCOLOR', (1, 0), (1, -1), colors.HexColor('#7F8C8D')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(meta_table)
        story.append(Spacer(1, 20))

        # Process each ad
        ads = result_data.get('ads', [])

        print(f"📊 Processing {len(ads)} ads for PDF generation")

        for idx, ad in enumerate(ads, 1):
            # Skip irrelevant ads
            if ad.get('status') == 'skipped_irrelevant':
                print(f"   Skipping ad #{idx} (marked as irrelevant)")
                continue

            print(f"   Processing ad #{idx}")
            story.append(PageBreak())

            # Ad header
            story.append(Paragraph(f"Ad Analysis #{idx}", self.styles['SectionHeader']))
            story.append(Spacer(1, 12))

            # Original ad section - support both 'original' and 'original_ad' keys
            original = ad.get('original', ad.get('original_ad', {}))
            story.append(Paragraph("Original Ad", self.styles['SubsectionHeader']))

            # Original image - support both 'image_url' and 'url' keys
            image_url = original.get('image_url') or original.get('url')
            if image_url:
                print(f"      Adding original image: {image_url[:50]}...")
                story.append(Paragraph("<b>Original Creative:</b>", self.styles['CustomBody']))
                self._add_image_to_story(story, image_url, max_width=4*inch, max_height=3*inch)

            # Original ad copy
            ad_copy = original.get('ad_copy', {})
            if ad_copy:
                story.append(Paragraph("<b>Headline:</b>", self.styles['CustomBody']))
                story.append(Paragraph(ad_copy.get('headline', 'N/A'), self.styles['Metadata']))
                story.append(Spacer(1, 6))

                story.append(Paragraph("<b>Primary Text:</b>", self.styles['CustomBody']))
                primary_text = ad_copy.get('primary_text', 'N/A').replace('\n', '<br/>')
                story.append(Paragraph(primary_text, self.styles['Metadata']))
                story.append(Spacer(1, 6))

                story.append(Paragraph(f"<b>CTA:</b> {ad_copy.get('cta_button', 'N/A')}", self.styles['Metadata']))
                story.append(Spacer(1, 12))

            # Original metrics
            original_metrics = ad.get('original_metrics', {})
            if original_metrics:
                story.append(Paragraph("<b>Original Performance Metrics:</b>", self.styles['CustomBody']))
                metrics_data = [
                    ['Impressions:', original_metrics.get('impressions', 'N/A')],
                    ['CTR:', original_metrics.get('ctr', 'N/A')],
                    ['CPC:', original_metrics.get('cpc', 'N/A')],
                    ['Estimated Spend:', original_metrics.get('estimated_spend', 'N/A')],
                ]
                metrics_table = Table(metrics_data, colWidths=[1.5*inch, 2*inch])
                metrics_table.setStyle(TableStyle([
                    ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, -1), 9),
                    ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#2C3E50')),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                ]))
                story.append(metrics_table)
                story.append(Spacer(1, 16))

            # Generated variations - support both 'variations' and 'generated_variations' keys
            variations = ad.get('variations', ad.get('generated_variations', []))
            if variations:
                print(f"      Adding {len(variations)} variations")
                story.append(Paragraph(f"Generated Variations ({len(variations)} versions)", self.styles['SectionHeader']))
                story.append(Spacer(1, 12))

                for var_idx, variation in enumerate(variations, 1):
                    story.append(Paragraph(
                        f"Variation {var_idx}: {variation.get('variation_name', 'Untitled')}",
                        self.styles['SubsectionHeader']
                    ))

                    # Creative direction
                    creative_direction = variation.get('creative_direction', '')
                    if creative_direction:
                        story.append(Paragraph("<b>Creative Strategy:</b>", self.styles['CustomBody']))
                        story.append(Paragraph(creative_direction, self.styles['Metadata']))
                        story.append(Spacer(1, 8))

                    # Generated image
                    var_image = variation.get('image', {})
                    if var_image.get('url'):
                        story.append(Paragraph("<b>Generated Creative:</b>", self.styles['CustomBody']))
                        self._add_image_to_story(story, var_image['url'], max_width=4*inch, max_height=3*inch)

                    # Variation ad copy
                    var_copy = variation.get('ad_copy', {})
                    if var_copy:
                        story.append(Paragraph("<b>Headline:</b>", self.styles['CustomBody']))
                        story.append(Paragraph(var_copy.get('headline', 'N/A'), self.styles['Metadata']))
                        story.append(Spacer(1, 6))

                        story.append(Paragraph("<b>Primary Text:</b>", self.styles['CustomBody']))
                        var_primary = var_copy.get('primary_text', 'N/A').replace('\n', '<br/>')
                        story.append(Paragraph(var_primary, self.styles['Metadata']))
                        story.append(Spacer(1, 6))

                        story.append(Paragraph("<b>Description:</b>", self.styles['CustomBody']))
                        var_desc = var_copy.get('description', 'N/A').replace('\n', '<br/>')
                        story.append(Paragraph(var_desc, self.styles['Metadata']))
                        story.append(Spacer(1, 8))

                    # Expected metrics
                    expected_metrics = variation.get('expected_metrics', {})
                    if expected_metrics:
                        story.append(Paragraph("<b>Projected Performance:</b>", self.styles['CustomBody']))
                        exp_metrics_data = [
                            ['Impressions:', expected_metrics.get('impressions', 'N/A')],
                            ['CTR:', expected_metrics.get('ctr', 'N/A')],
                            ['CPC:', expected_metrics.get('cpc', 'N/A')],
                            ['Estimated Spend:', expected_metrics.get('estimated_spend', 'N/A')],
                        ]
                        exp_metrics_table = Table(exp_metrics_data, colWidths=[1.5*inch, 2*inch])
                        exp_metrics_table.setStyle(TableStyle([
                            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                            ('FONTSIZE', (0, 0), (-1, -1), 9),
                            ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#2C3E50')),
                            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                        ]))
                        story.append(exp_metrics_table)

                    if var_idx < len(variations):
                        story.append(Spacer(1, 20))

        # Build PDF
        doc.build(story)
        return pdf_path

    def upload_to_supabase(self, pdf_path: str, filename: str) -> str:
        """
        Upload PDF to Supabase Storage

        Args:
            pdf_path: Local path to PDF file
            filename: Name for the file in storage

        Returns:
            Public URL of uploaded PDF
        """
        bucket_name = "ad-reports"

        # Ensure bucket exists
        try:
            self.supabase.storage.get_bucket(bucket_name)
        except:
            self.supabase.storage.create_bucket(bucket_name, {"public": True})

        # Upload file
        with open(pdf_path, 'rb') as f:
            file_data = f.read()

        storage_path = f"reports/{filename}"
        self.supabase.storage.from_(bucket_name).upload(
            storage_path,
            file_data,
            {"content-type": "application/pdf"}
        )

        # Get public URL
        public_url = self.supabase.storage.from_(bucket_name).get_public_url(storage_path)
        return public_url

    def generate_and_upload(self, result_data: Dict[str, Any], job_id: str) -> str:
        """
        Generate PDF and upload to Supabase

        Args:
            result_data: Ad generation result
            job_id: Unique job identifier

        Returns:
            Public URL of uploaded PDF
        """
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        keyword = result_data.get('metadata', {}).get('base_keyword', 'ad_report')
        safe_keyword = ''.join(c for c in keyword if c.isalnum() or c in (' ', '_')).replace(' ', '_')
        filename = f"ad_report_{safe_keyword}_{timestamp}_{job_id[:8]}.pdf"

        # Generate PDF
        pdf_path = self.generate_report(result_data, filename)

        # Upload to Supabase
        public_url = self.upload_to_supabase(pdf_path, filename)

        # Clean up local file
        if os.path.exists(pdf_path):
            os.remove(pdf_path)

        return public_url
