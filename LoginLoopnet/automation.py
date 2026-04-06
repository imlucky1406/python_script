from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


service = Service(r"C:\Users\lucky\Documents\chromedriver-win64\chromedriver.exe")
options = Options()
options.add_experimental_option("detach", True)

driver = webdriver.Chrome(service=service, options=options)
driver.get("https://www.loopnet.com/")

wait = WebDriverWait(driver, 15)

sign_in_btn = driver.find_element(By.XPATH,'//*[@id="top"]/section[1]/header/nav/div[3]/ul/li[1]/div')
sign_in_btn.click()

email_field = driver.find_element(By.ID, "SignUpEmail")
email_field.send_keys("luckykumar201210107505@gmail.com")

continue_btn= driver.find_element(By.XPATH, '//*[@id="top"]/section[1]/div[2]/div[2]/div[2]/div/div[2]/form[2]/section/div[7]/div/button')
continue_btn.click()

password_field = wait.until(
    EC.element_to_be_clickable((By.ID, "showhidepassword"))
)
password_field.clear()
password_field.send_keys("@Lucky12")

login_btn= driver.find_element(By.XPATH, '//*[@id="top"]/section[1]/div[2]/div[2]/div[2]/div/div[2]/form[1]/section/div[3]/div[3]/button')
login_btn.click()


