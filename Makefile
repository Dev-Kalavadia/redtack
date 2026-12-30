.PHONY: all test clean
all: review
review: main.blood package.blood
	blood build -o review
test: review
	blood check
	blood lint
	blood test
	./smoke.sh
	python3 -m unittest discover -s tests
clean:
	rm -f review
