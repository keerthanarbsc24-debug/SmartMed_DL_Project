
import streamlit as st

from ocr import analyze_medicine_image


st.set_page_config(
    page_title="SmartMed OCR Test",
    layout="centered"
)

st.title("SmartMed OCR Testing")

st.write(
    "Upload a medicine packaging photo "
    "to test automatic text extraction."
)

uploaded_image = st.file_uploader(
    "Upload medicine image",
    type=["jpg", "jpeg", "png"]
)

if uploaded_image:

    st.image(
        uploaded_image,
        caption="Uploaded image",
        use_container_width=True
    )

    if st.button(
        "Extract Medicine Details",
        type="primary"
    ):

        with st.spinner(
            "Reading medicine packaging..."
        ):

            result = analyze_medicine_image(
                uploaded_image
            )

        if result["success"]:

            st.success("Text extraction completed!")

            st.subheader("Extracted Details")

            details = result["details"]

            st.write("Medicine Name:", details["name"])

            st.write("Brand:", details["brand"])

            st.write("Strength:", details["strength"])

            st.write("Batch Number:", details["batch_number"])

            st.write("Expiry Date:", details["expiry_date"])

            st.write("Medicine Form:", details["category"])

            st.divider()

            st.subheader("Complete Extracted Text")

            st.text(result["text"])

        else:

            st.error(result["error"])
